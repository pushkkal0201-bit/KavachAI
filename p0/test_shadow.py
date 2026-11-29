import hashlib
import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
import threading
from time import monotonic, perf_counter, sleep, time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from evaluation_api import EvaluationRun, save_evaluation
from main import app
from test_authorization import keyfile
from test_evaluation_comparison import run_report
from test_optional_models import make_local_onnx


@pytest.mark.parametrize("managed", [False, True])
def test_real_onnx_shadow_cannot_change_primary_result(tmp_path, monkeypatch, managed):
    role_file, tokens, _ = keyfile(tmp_path, "shadow-fixture")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(role_file))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'shadow.db'}")
    monkeypatch.setenv("KAVACH_MODEL_ARTIFACT_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "synthetic-operator")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "synthetic-audit")
    for headers in tokens.values():
        headers["X-Operator-Key"] = "synthetic-operator"
    if managed:
        pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        signing = tmp_path / "signing.pem"
        signing.write_bytes(Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ))
        monkeypatch.setenv("KAVACH_DECISION_SIGNING_KEY_PATH", str(signing))
    primary_dir, candidate_dir = tmp_path / "primary", tmp_path / "candidate"
    primary_dir.mkdir()
    candidate_dir.mkdir()
    primary_graph = make_local_onnx(primary_dir)
    candidate_graph = make_local_onnx(candidate_dir, logit=4.0)
    primary_digest = hashlib.sha256(primary_graph.read_bytes()).hexdigest()
    candidate_digest = hashlib.sha256(candidate_graph.read_bytes()).hexdigest()
    candidate_graph.rename(tmp_path / f"{candidate_digest}.onnx")
    monkeypatch.setenv("KAVACH_MODEL_PATH", str(primary_dir))
    monkeypatch.setenv("KAVACH_ONNX_GRAPH", str(primary_graph))
    monkeypatch.setenv("KAVACH_MODEL_SHA256", primary_digest)
    command.upgrade(Config("alembic.ini"), "head")

    root = "/v1/model-lifecycle"
    with TestClient(app) as client:
        if managed:
            register_champion(client, tokens["ml_engineer"], primary_graph, primary_digest, tmp_path)
        save_evaluation(app.state.storage.engine, EvaluationRun(
            id="a" * 32, created_at=time(), sample_count=6, elapsed_seconds=1,
            model_sha256=candidate_digest, report=run_report("candidate"),
        ))
        assert client.post("/v1/models", headers=tokens["ml_engineer"], json={
            "sha256": candidate_digest, "source": "https://example.invalid/model", "revision": "candidate",
            "license": "CC0-1.0", "format": "onnx",
        }).status_code == 201
        assert client.post(f"{root}/versions", headers=tokens["ml_engineer"], json={
            "sha256": candidate_digest, "family": "fixture", "summary": "Synthetic",
            "limitations": "Synthetic logits", "runtime": "onnxruntime",
            "minimum_ram_mib": 64, "labels": {"risk": "risk"}, "evaluation_id": "a" * 32,
        }).status_code == 201
        assert client.post(f"{root}/versions/{candidate_digest}/review", headers=tokens["administrator"], json={
            "action": "approve_advisory", "reason": "Synthetic shadow integration",
        }).status_code == 200

    monkeypatch.setenv("KAVACH_SHADOW_CANDIDATE_SHA256", candidate_digest)
    monkeypatch.setenv("KAVACH_SHADOW_TOKENIZER_DIRECTORY", str(candidate_dir))
    monkeypatch.setenv("KAVACH_SHADOW_SAMPLING_KEY", "synthetic-shadow-sampling-key-000000")
    monkeypatch.setenv("KAVACH_SHADOW_SAMPLE_PERCENT", "100")
    if managed:
        with TestClient(app) as client:
            path = start_deployment(client, tokens, primary_digest, candidate_digest)
        with TestClient(app) as client:
            restored = client.get(path, headers=tokens["auditor"]).raise_for_status().json()
            assert restored["state"] == "ROLLED_BACK"
            assert client.post("/v1/moderate", headers=tokens["developer"], json={
                "text": "A bench by the orchard.",
            }).raise_for_status().json()["scores"] == {"risk": 0.5}
        return
    with TestClient(app) as client:
        response = client.post("/v1/moderate", headers=tokens["developer"], json={"text": "Hello garden"})
        assert response.json()["scores"] == {"risk": 0.5}
        assert response.json()["decision"] == "REVIEW"
        deadline = monotonic() + 6
        windows = []
        while monotonic() < deadline and not windows:
            windows = client.get(f"{root}/shadow", headers=tokens["auditor"]).json()
            sleep(0.02)
        assert windows[0]["candidate"] == candidate_digest and windows[0]["primary"] == primary_digest
        assert windows[0]["scored"] == 1 and windows[0]["disagreed"] == 1
        assert "Hello garden" not in str(windows)
        assert client.get(f"{root}/shadow", headers=tokens["developer"]).status_code == 403

        # Hold a candidate execution to verify the deadline independently of runtime timing.
        runner = app.state.shadow
        runner.inference.timeout = 0.01
        gate = threading.Event()
        monkeypatch.setattr(runner.inference, "run", lambda *_args, **_kwargs: gate.wait(timeout=2))
        try:
            timed = client.post("/v1/moderate", headers=tokens["developer"], json={"text": "Another garden"})
            assert timed.json()["scores"] == {"risk": 0.5}
            deadline = monotonic() + 5
            while monotonic() < deadline:
                windows = client.get(f"{root}/shadow", headers=tokens["auditor"]).json()
                if windows[0]["failed"] == 1:
                    break
                sleep(0.02)
            assert windows[0]["failed"] == 1 and windows[0]["scored"] == 1
        finally:
            gate.set()

    with TestClient(app) as client:
        windows = client.get(f"{root}/shadow", headers=tokens["auditor"]).json()
        assert windows[0]["scored"] == 1 and windows[0]["failed"] == 1


def register_champion(client, headers, graph, digest, root):
    (root / f"{digest}.onnx").write_bytes(graph.read_bytes())
    save_evaluation(app.state.storage.engine, EvaluationRun(
        id="b" * 32, created_at=time(), sample_count=6, elapsed_seconds=1,
        model_sha256=digest, report=run_report("champion"),
    ))
    assert client.post("/v1/models", headers=headers, json={
        "sha256": digest, "source": "https://example.invalid/model", "revision": "champion",
        "license": "CC0-1.0", "format": "onnx",
    }).status_code == 201
    assert client.post("/v1/model-lifecycle/versions", headers=headers, json={
        "sha256": digest, "family": "fixture", "summary": "Synthetic",
        "limitations": "Synthetic logits", "runtime": "onnxruntime",
        "minimum_ram_mib": 64, "labels": {"risk": "risk"}, "evaluation_id": "b" * 32,
    }).status_code == 201


def wait_health(client, path, tokens, status):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        response = client.get(f"{path}/health", headers=tokens["auditor"]).raise_for_status().json()
        if response["status"] == status:
            return response
        sleep(0.02)
    pytest.fail(f"Expected {status}; observed {response}")


def start_deployment(client, tokens, primary, candidate):
    admin = tokens["administrator"]
    engineer = tokens["ml_engineer"]
    model = f"/v1/model-lifecycle/versions/{candidate}"
    comparison = client.post(f"{model}/comparisons", headers=engineer, json={"baseline": primary}).raise_for_status().json()
    assert comparison["status"] == "no_detected_regression"
    approval = next(item["event"]["id"] for item in client.get(f"{model}/events", headers=admin).json()
                    if item["event"]["action"] == "approve_advisory")
    config = {"champion": primary, "candidate": candidate, "environment": "local", "stages": [100],
              "shadow_percent": 100, "min_samples": 1, "max_disagreement_rate": 1}
    item = client.post("/v1/deployments", headers=engineer, json=config).raise_for_status().json()
    assert item["state"] == "DRAFT"
    path = f"/v1/deployments/{item['id']}"
    assert client.get(path, headers=tokens["developer"]).status_code == 403
    assert client.get(path, headers={"X-Operator-Key": admin["X-Operator-Key"]}).status_code == 401
    assert client.get("/v1/deployments", headers=tokens["auditor"]).json() == [item]
    assert client.get(f"{path}/health", headers=tokens["auditor"]).json()["available_actions"] == []
    assert client.get(f"{path}/health", headers=engineer).json()["available_actions"] == ["request_evaluation"]
    assert client.get("/v1/deployments/" + "f" * 32, headers=tokens["auditor"]).status_code == 404
    assert client.post("/v1/deployments", headers=engineer, json=config).status_code == 409

    def payload(action, reference=None):
        return {"operation_id": uuid4().hex, "action": action, "expected_revision": item["revision"],
                "reason": "Synthetic deployment verification", "reference": reference}

    def change(action, reference=None):
        return client.post(f"{path}/transitions", headers=admin, json=payload(action, reference))

    assert change("start_shadow").status_code == 409
    choices = [payload("request_evaluation"), payload("request_evaluation")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda body: client.post(f"{path}/transitions", headers=engineer, json=body), choices))
    assert sorted(response.status_code for response in replies) == [200, 409]
    item = next(response.json() for response in replies if response.status_code == 200)
    assert change("bind_evaluation", "e" * 32).status_code == 409
    item = change("bind_evaluation", comparison["comparison_id"]).raise_for_status().json()
    assert client.post(f"{path}/transitions", headers=engineer, json=payload("bind_approval", approval)).status_code == 403
    item = change("bind_approval", approval).raise_for_status().json()
    item = change("start_shadow").raise_for_status().json()
    assert change("prepare_canary").status_code == 409
    assert wait_health(client, path, tokens, "missing")["observations"]["scored"] == 0

    def moderate(text):
        response = client.post("/v1/moderate", headers=tokens["developer"], json={"text": text}).raise_for_status()
        assert response.json()["scores"] == {"risk": 0.5}

    moderate("A garden beside the library.")
    shadow = wait_health(client, path, tokens, "healthy")
    assert shadow["observations"]["disagreed"] == 1
    item = change("prepare_canary").raise_for_status().json()
    item = change("advance").raise_for_status().json()
    assert item["stage"] == 0 and item["serving_changed"] is False
    passport = client.post("/v1/decisions", headers=tokens["developer"], json={
        "text": "A quiet afternoon in the orchard.",
    }).raise_for_status().json()
    passport_path = f"/v1/decisions/{passport['id']}"
    reference = passport["text_deployment"]
    assert reference["revision"] == item["revision"] and reference["state"] == "CANARY_ACTIVE"
    assert reference["champion_sha256"] == primary and reference["candidate_sha256"] == candidate
    assert reference["approval_id"] == approval and reference["assignment"] == "champion_only"
    assert client.get(f"{passport_path}/verify", headers=tokens["auditor"]).json()["status"] == "verified"
    moderate("An orchard beside the road.")
    # Stage recording starts at zero, independent of previous shadow measurements.
    canary = wait_health(client, path, tokens, "healthy")
    assert canary["observations"]["scored"] == 1
    assert change("advance").status_code == 409

    runner = app.state.shadow
    original = runner.inference.run
    original_timeout = runner.inference.timeout
    release = threading.Event()
    runner.inference.timeout = 0.01
    runner.inference.run = lambda *_args, **_kwargs: release.wait(timeout=2)
    try:
        moderate("The apple tree has blossoms.")
        assert wait_health(client, path, tokens, "degraded")["observations"]["failed"] == 1
        item = client.get(path, headers=admin).raise_for_status().json()
        assert item["state"] == "PAUSED"
    finally:
        release.set()
        runner.inference.run = original
        runner.inference.timeout = original_timeout
    rollback = payload("rollback")
    rollback_started = perf_counter()
    rolled_back = client.post(f"{path}/transitions", headers=admin, json=rollback).raise_for_status().json()
    rollback_seconds = perf_counter() - rollback_started
    assert rolled_back["state"] == "ROLLED_BACK" and rolled_back["rollback_target"] == primary
    assert client.post(f"{path}/transitions", headers=admin, json=rollback).json() == rolled_back
    moderate("The orchard is open.")
    graph = client.get(f"{passport_path}/graph", headers=tokens["auditor"]).raise_for_status().json()
    historical = next(node for node in graph["nodes"] if node["kind"] == "deployment")
    assert historical["attributes"] == reference
    assert client.post(f"{passport_path}/replay", headers=tokens["reviewer"]).json() == passport["assessment"]
    events = client.get(f"{path}/events", headers=tokens["auditor"]).raise_for_status().json()
    assert all(row["verified"] for row in events)
    assert [row["event"]["snapshot"]["state"] for row in events][-3:] == ["PAUSED", "ROLLBACK_PENDING", "ROLLED_BACK"]
    assert events[-1]["event"]["actor"]["tenant"] == "shadow-fixture"
    from storage import deployment_events
    with app.state.storage.engine.begin() as conn:
        conn.execute(deployment_events.update().where(deployment_events.c.revision == 1).values(signature="0" * 64))
    assert client.get(f"{path}/events", headers=tokens["auditor"]).status_code == 409
    if destination := os.environ.get("KAVACH_GUARDIAN_EVIDENCE"):
        from importlib.metadata import version
        from platform import python_version

        Path(destination).write_text(json.dumps({
            "workload": "two local constant-logit CPU ONNX graphs with benign synthetic text",
            "python": python_version(), "onnxruntime": version("onnxruntime"),
            "shadow_observations": shadow["observations"],
            "canary_observations": canary["observations"], "rollback_http_seconds": rollback_seconds,
        }, indent=2) + "\n", encoding="utf-8")
    return path
