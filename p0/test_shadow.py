import hashlib
import threading
from time import monotonic, sleep, time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from evaluation_api import EvaluationRun, save_evaluation
from main import app
from test_authorization import keyfile
from test_evaluation_comparison import run_report
from test_optional_models import make_local_onnx


def test_real_onnx_shadow_cannot_change_primary_result(tmp_path, monkeypatch):
    role_file, tokens, _ = keyfile(tmp_path, "shadow-fixture")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(role_file))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'shadow.db'}")
    monkeypatch.setenv("KAVACH_MODEL_ARTIFACT_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "synthetic-operator")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "synthetic-audit")
    for headers in tokens.values():
        headers["X-Operator-Key"] = "synthetic-operator"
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
