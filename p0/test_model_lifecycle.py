import hashlib
from concurrent.futures import ThreadPoolExecutor
from time import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from evaluation_api import EvaluationRun, save_evaluation
from main import app
from storage import model_version_events, model_versions
from test_authorization import keyfile
from test_evaluation_comparison import run_report


def test_bound_model_lifecycle_and_signed_comparison(tmp_path, monkeypatch):
    role_file, tokens, _ = keyfile(tmp_path, "orchard")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(role_file))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'lifecycle.db'}")
    monkeypatch.setenv("KAVACH_MODEL_ARTIFACT_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "synthetic-operator")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "synthetic-audit")
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "0014_drift_monitoring")
    command.upgrade(config, "head")
    for headers in tokens.values():
        headers["X-Operator-Key"] = "synthetic-operator"
    root = "/v1/model-lifecycle/versions"
    review = {"action": "approve_advisory", "reason": "Synthetic engineering review"}
    with TestClient(app) as api:
        engine = app.state.storage.engine
        assert "model_version_events" in inspect(engine).get_table_names()
        digests = []
        for index, revision in enumerate(("one", "two"), start=1):
            data = f"synthetic artifact identity {revision}".encode()
            digest = hashlib.sha256(data).hexdigest()
            local_file = tmp_path / f"{digest}.safetensors"
            local_file.write_bytes(data)
            assert api.post("/v1/models", headers=tokens["ml_engineer"], json={
                "sha256": digest, "source": "https://example.invalid/model", "revision": revision,
                "license": "CC0-1.0", "format": "safetensors",
            }).status_code == 201
            ident = str(index) * 32
            card = {
                "sha256": digest, "family": "fixture", "summary": "Synthetic card", "limitations": "Advisory fixture",
                "runtime": "transformers", "minimum_ram_mib": 64, "languages": ["en", "hi"],
                "labels": {"risk": "risk"}, "evaluation_id": ident,
            }
            assert api.post(root, headers=tokens["ml_engineer"], json=card).status_code == 409
            save_evaluation(engine, EvaluationRun(
                id=ident, created_at=time(), sample_count=6, elapsed_seconds=index,
                model_sha256=digest, report=run_report(revision, reverse=index == 2),
            ))
            local_file.write_bytes(b"changed")
            assert api.post(root, headers=tokens["ml_engineer"], json=card).status_code == 409
            local_file.write_bytes(data)
            submitter = "administrator" if index == 1 else "ml_engineer"
            response = api.post(root, headers=tokens[submitter], json=card)
            assert response.status_code == 201
            assert response.json()["status"] == "candidate"
            assert api.post(root, headers=tokens["ml_engineer"], json=card).status_code == 409
            digests.append(digest)
        baseline, candidate = digests
        page_route = root + "/page"
        assert api.get(page_route, headers=tokens["developer"]).status_code == 403
        first = api.get(page_route, headers=tokens["auditor"], params={"limit": 1, "family": "fixture"}).raise_for_status().json()
        second = api.get(page_route, headers=tokens["auditor"], params={"cursor": first["next_cursor"]}).raise_for_status().json()
        assert [row["card"]["sha256"] for row in first["items"] + second["items"]] == sorted(digests)
        assert second["next_cursor"] is None
        assert api.get(page_route, headers=tokens["auditor"], params={"family": "absent"}).json()["items"] == []
        assert api.get(page_route, headers=tokens["auditor"], params={"cursor": "invalid"}).status_code == 422
        path = f"{root}/{candidate}"
        assert api.post(f"{root}/{baseline}/review", headers=tokens["administrator"], json=review).status_code == 403
        assert api.post(f"{path}/review", headers=tokens["ml_engineer"], json=review).status_code == 403
        assert api.get(path, headers=tokens["developer"]).status_code == 403
        assert api.get(path, headers={"X-API-Key": tokens["auditor"]["X-API-Key"]}).status_code == 403
        with ThreadPoolExecutor(max_workers=2) as pool:
            reviews = list(pool.map(lambda _: api.post(f"{path}/review", headers=tokens["administrator"], json=review),
                                    range(2)))
        assert sorted(response.status_code for response in reviews) == [200, 409]
        approved = next(response.json() for response in reviews if response.status_code == 200)
        assert approved["status"] == "advisory_approved" and approved["serving_eligible"] is False
        comparison = api.post(f"{path}/comparisons", headers=tokens["ml_engineer"], json={"baseline": baseline}).json()
        assert comparison["status"] == "regression" and comparison["latency_regression"]
        assert comparison["production_approved"] is False
        assert any(row["group"] == "hi:ranking" and row["regression"] for row in comparison["changes"])

        with engine.begin() as conn:
            conn.execute(model_versions.update().where(model_versions.c.sha256 == candidate).values(expires_at=1))
        assert api.get(path, headers=tokens["auditor"]).json()["status"] == "expired"
        expired = api.get(page_route, headers=tokens["auditor"], params={"status": "expired"}).raise_for_status().json()
        assert [row["card"]["sha256"] for row in expired["items"]] == [candidate]
        revoke = api.post(f"{path}/review", headers=tokens["administrator"],
                          json={"action": "revoke", "reason": "Review withdrawn"})
        assert revoke.json()["status"] == "revoked"

    with TestClient(app) as api:
        history = api.get(f"{path}/events", headers=tokens["auditor"]).json()
        assert [item["event"]["action"] for item in history] == ["submitted", "approve_advisory", "compared", "revoke"]
        assert all(item["verified"] for item in history)
        assert history[0]["event"]["actor"]["tenant"] == "orchard"
        assert api.put(f"/v1/models/{candidate}/retire", headers=tokens["ml_engineer"]).status_code == 200
        assert api.get(path, headers=tokens["auditor"]).json()["status"] == "retired"
        retired = api.get(root + "/page", headers=tokens["auditor"], params={"status": "retired"}).raise_for_status().json()
        assert [row["card"]["sha256"] for row in retired["items"]] == [candidate]
        with app.state.storage.engine.begin() as conn:
            conn.execute(model_version_events.update().values(signature="0" * 64))
        assert api.get(f"{path}/events", headers=tokens["auditor"]).status_code == 409
