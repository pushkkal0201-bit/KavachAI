import hashlib
import json
import os
import secrets

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app

ROLES = ("administrator", "ml_engineer", "reviewer", "developer", "policy_manager", "auditor")


def keyfile(directory, tenant):
    plaintext = {role: secrets.token_urlsafe(32) for role in ROLES}
    entries = [{
        "principal": f"{role}-fixture", "role": role, "sha256": hashlib.sha256(key.encode()).hexdigest(),
    } for role, key in plaintext.items()]
    expired = secrets.token_urlsafe(32)
    entries.append({
        "principal": "expired-fixture", "role": "developer",
        "sha256": hashlib.sha256(expired.encode()).hexdigest(), "expires_at": 1,
    })
    path = directory / f"{tenant}.json"
    path.write_text(json.dumps({"tenant": tenant, "credentials": entries}), encoding="utf-8")
    return path, {role: {"X-API-Key": key} for role, key in plaintext.items()}, {"X-API-Key": expired}


def test_role_surface_and_actor_provenance(tmp_path, monkeypatch):
    file, tokens, expired = keyfile(tmp_path, "tenant-a")
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'tenant-a.db'}")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(file))
    monkeypatch.setenv("API_KEY", "legacy-fixture-key")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        assert client.get("/v1/status").status_code == 401
        assert client.get("/v1/status", headers={"X-API-Key": "legacy-fixture-key"}).status_code == 401
        assert client.get("/v1/status", headers=expired).status_code == 401
        assert client.post("/v1/decisions", json={"text": "Garden"}, headers=tokens["auditor"]).status_code == 403
        passport = client.post("/v1/decisions", json={"text": "Garden"}, headers=tokens["developer"]).json()
        assert passport["actor"] == {"role": "developer", "principal": "developer-fixture", "tenant": "tenant-a"}
        assert client.get("/v1/auth/whoami", headers=tokens["developer"]).json() == passport["actor"]
        review_path = f"/v1/reviews/{passport['review_id']}/resolve"
        assert client.post(review_path, json={"status": "approved"}, headers=tokens["developer"]).status_code == 403
        assert client.post(review_path, json={"status": "approved", "reason_code": "policy_applies"},
                           headers=tokens["reviewer"]).status_code == 200
        assert client.post(review_path, json={"status": "approved", "reason_code": "other"},
                           headers=tokens["reviewer"]).status_code == 200
        history_path = f"/v1/reviews/{passport['review_id']}/events"
        history = client.get(history_path, headers=tokens["auditor"]).raise_for_status().json()
        assert len(history) == 1 and history[0]["reason_code"] == "policy_applies"
        assert history[0]["decision_id"] == passport["id"]
        assert history[0]["authorization"] == "tenant_role"
        assert history[0]["actor"] == {"role": "reviewer", "principal": "reviewer-fixture", "tenant": "tenant-a"}
        assert client.get(history_path, headers=tokens["developer"]).status_code == 403
        assert client.get("/v1/evaluations", headers=tokens["ml_engineer"]).status_code == 200
        assert client.post("/v1/policies", json={
            "weights": {"possible_email": 3}, "escalation_threshold": 3,
        }, headers=tokens["policy_manager"]).status_code == 201
        assert client.get(f"/v1/decisions/{passport['id']}", headers=tokens["auditor"]).status_code == 200
        graph_path = f"/v1/decisions/{passport['id']}/graph"
        assert client.get(graph_path).status_code == 401
        assert client.get("/v1/decisions/" + "a" * 32 + "/graph", headers=tokens["auditor"]).status_code == 404
        graph = client.get(graph_path, headers=tokens["auditor"]).raise_for_status().json()
        nodes = {node["id"]: node for node in graph["nodes"]}
        assert nodes["review"]["attributes"]["status"] == "approved"
        assert nodes["reviewer"]["attributes"] == history[0]["actor"]
        assert nodes["review-outcome"]["attributes"]["reason_code"] == "policy_applies"
        assert nodes["actor"]["attributes"]["principal"] == "developer-fixture"
        assert any(edge["relation"] == "informed" for edge in graph["edges"])
        assert all(edge["source"] in nodes and edge["target"] in nodes for edge in graph["edges"])
        assert "Garden" not in json.dumps(graph)
        limited_graph = client.get(graph_path, headers=tokens["developer"]).raise_for_status().json()
        limited_review = next(node for node in limited_graph["nodes"] if node["id"] == "review")
        assert limited_review["attributes"] == {"id": passport["review_id"]}
        assert not any(node["kind"] in {"reviewer", "review_outcome"} for node in limited_graph["nodes"])
        assert client.get("/v1/privacy/reports/" + "a" * 32, headers=tokens["auditor"]).status_code == 403


def test_separate_tenant_databases_and_binding(tmp_path, monkeypatch):
    a, tokens_a, _ = keyfile(tmp_path, "tenant-a")
    b, tokens_b, _ = keyfile(tmp_path, "tenant-b")
    url = f"sqlite:///{tmp_path / 'first.db'}"
    config = Config("alembic.ini")
    monkeypatch.setenv("KAVACH_DATABASE_URL", url)
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(a))
    command.upgrade(config, "head")
    with TestClient(app) as client:
        first = client.post("/v1/decisions", json={"text": "Garden"}, headers=tokens_a["developer"]).json()
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(b))
    with pytest.raises(RuntimeError, match="bound to a different tenant"), TestClient(app):
        pass
    monkeypatch.delenv("KAVACH_ROLE_KEYFILE")
    with pytest.raises(RuntimeError, match="requires role credentials"), TestClient(app):
        pass

    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'second.db'}")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(b))
    command.upgrade(config, "head")
    with TestClient(app) as client:
        first_path = f"/v1/decisions/{first['id']}"
        assert client.get(first_path, headers=tokens_a["reviewer"]).status_code == 401
        assert client.get(first_path, headers=tokens_b["reviewer"]).status_code == 404
        assert client.get("/v1/decisions", headers=tokens_b["auditor"]).json() == []
        assert client.get(f"{first_path}/graph", headers=tokens_b["reviewer"]).status_code == 404
        assert client.get(f"/v1/reviews/{first['review_id']}/events", headers=tokens_b["reviewer"]).status_code == 404


def test_policy_approval_gate_and_version_comparison(tmp_path, monkeypatch):
    config, tokens, _ = keyfile(tmp_path, "tenant-a")
    monkeypatch.setenv("KAVACH_DATABASE_URL", os.getenv(
        "KAVACH_POLICY_TEST_DATABASE", f"sqlite:///{tmp_path / 'approval.db'}",
    ))
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(config))
    monkeypatch.setenv("KAVACH_POLICY_APPROVAL_REQUIRED", "true")
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "operator-fixture-key")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "audit-fixture-key")
    command.upgrade(Config("alembic.ini"), "head")
    manager = {**tokens["policy_manager"], "X-Operator-Key": "operator-fixture-key"}
    admin = {**tokens["administrator"], "X-Operator-Key": "operator-fixture-key"}
    with TestClient(app) as client:
        base = client.post("/v1/policies", headers=manager, json={
            "weights": {"possible_email": 3}, "escalation_threshold": 5,
        }).raise_for_status().json()
        candidate = client.post("/v1/policies", headers=manager, json={
            "weights": {"possible_email": 8}, "escalation_threshold": 7,
        }).raise_for_status().json()
        path = f"/v1/policies/{candidate['id']}"
        self_authored = client.post("/v1/policies", headers=admin, json={
            "weights": {"possible_email": 6}, "escalation_threshold": 7,
        }).raise_for_status().json()
        assert client.post(f"/v1/policies/{self_authored['id']}/approval",
                           headers=admin, json={"status": "approved"}).status_code == 403
        assert client.put(f"{path}/activate", headers=manager).status_code == 409
        assert client.post(f"{path}/approval", headers=manager, json={"status": "approved"}).status_code == 403
        approved = client.post(f"{path}/approval", headers=admin, json={"status": "approved"})
        assert approved.status_code == 201 and approved.json()["resolved_by"] == "administrator-fixture"
        assert client.post(f"{path}/approval", headers=admin, json={"status": "rejected"}).status_code == 409
        assert client.put(f"{path}/activate", headers=manager).status_code == 200
        compare = client.get(f"/v1/policies/{base['id']}/compare/{candidate['id']}", headers=manager).json()
        assert compare["weight_changes"] == {"possible_email": 5}
        assert compare["escalation_threshold_change"] == 2
        decision = client.post("/v1/decisions", headers=tokens["developer"], json={
            "text": "A garden near the library.",
        }).raise_for_status().json()
        graph_path = f"/v1/decisions/{decision['id']}/graph"
        auditor_graph = client.get(graph_path, headers=tokens["auditor"]).raise_for_status().json()
        approval_node = next(node for node in auditor_graph["nodes"] if node["id"] == "approval")
        assert approval_node["attributes"]["actor"] == "administrator-fixture"
        assert approval_node["origin"] == "linked_record"
        developer_graph = client.get(graph_path, headers=tokens["developer"]).raise_for_status().json()
        assert not any(node["id"] == "approval" for node in developer_graph["nodes"])


def test_review_migration_preserves_historical_resolution_without_attribution(tmp_path, monkeypatch):
    from sqlalchemy import create_engine

    from storage import reviews

    url = f"sqlite:///{tmp_path / 'historical.db'}"
    monkeypatch.setenv("KAVACH_DATABASE_URL", url)
    role_file, tokens, _ = keyfile(tmp_path, "historical")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(role_file))
    config = Config("alembic.ini")
    command.upgrade(config, "0017_deployment_guardian")
    ident = "1" * 32
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(reviews.insert().values(
            id=ident, content_ref="00000000-0000-0000-0000-000000000002", category="moderation",
            status="approved", created_at=1.0, resolved_at=2.0,
        ))
    engine.dispose()
    command.upgrade(config, "head")
    command.downgrade(config, "0017_deployment_guardian")
    command.upgrade(config, "head")
    with TestClient(app) as client:
        path = f"/v1/reviews/{ident}"
        assert client.get(path, headers=tokens["auditor"]).raise_for_status().json()["status"] == "approved"
        assert client.get(f"{path}/events", headers=tokens["auditor"]).raise_for_status().json() == []
        assert client.post(f"{path}/resolve", headers=tokens["reviewer"],
                           json={"status": "approved"}).status_code == 200
        assert client.get(f"{path}/events", headers=tokens["auditor"]).json() == []


def test_review_page_filters_cursor_and_conflicting_resolution(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    path, keys, _ = keyfile(tmp_path, "review-page")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'reviews.db'}")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as api:
        admin, reviewer = keys["administrator"], keys["reviewer"]
        ids = [api.post("/v1/reviews", headers=admin, json={
            "content_ref": str(uuid4()), "category": category,
        }).raise_for_status().json()["id"] for category in ("moderation", "privacy", "moderation")]
        route = "/v1/reviews/page"
        assert api.get(route, headers=keys["developer"]).status_code == 403
        first = api.get(route, headers=reviewer, params={"limit": 1}).raise_for_status().json()
        assert first["items"][0]["id"] == ids[0]
        rest = api.get(route, headers=reviewer, params={"cursor": first["next_cursor"]}).raise_for_status().json()
        assert [row["id"] for row in rest["items"]] == ids[1:]
        newest = api.get(route, headers=reviewer, params={"order": "newest", "category": "moderation"}).json()
        assert [row["id"] for row in newest["items"]] == [ids[2], ids[0]]
        assert api.get(route, headers=reviewer, params={"cursor": "bad"}).status_code == 422
        assert api.get(route, headers=reviewer, params={"limit": 101}).status_code == 422
        target = f"/v1/reviews/{ids[0]}"
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda status: api.post(target + "/resolve", headers=reviewer,
                json={"status": status, "reason_code": "other"}), ("approved", "rejected")))
        assert sorted(reply.status_code for reply in replies) == [200, 409]
        event = api.get(target + "/events", headers=reviewer).raise_for_status().json()
        assert len(event) == 1 and event[0]["reason_code"] == "other"
        resolved = api.get(route, headers=keys["auditor"], params={"status": event[0]["outcome"]}).json()
        assert [row["id"] for row in resolved["items"]] == [ids[0]]
        assert len(api.get("/v1/reviews", headers=reviewer).json()) == 2
