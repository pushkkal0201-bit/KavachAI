import hashlib

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from artifacts import verify_file
from main import app
from storage import artifact_audit


def test_model_registry_retires_and_detects_audit_tampering(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'models.db'}")
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "synthetic-role-key")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "synthetic-signing-key")
    command.upgrade(Config("alembic.ini"), "head")
    path = tmp_path / "synthetic.onnx"
    path.write_bytes(b"Synthetic file for hash checks")
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    assert verify_file(path, sha256)
    assert not verify_file(path, "0" * 64)
    body = {"sha256": sha256, "source": "https://example.test/checkpoint", "revision": "fixture-1",
            "license": "CC0-1.0", "format": "onnx"}
    resource = f"/v1/models/{sha256}"
    headers = {"X-Operator-Key": "synthetic-role-key"}
    with TestClient(app) as client:
        assert client.post("/v1/models", json=body).status_code == 403
        assert client.post("/v1/models", json=body, headers=headers).status_code == 201
        assert client.post("/v1/models", json=body, headers=headers).status_code == 409
        assert client.put(resource + "/retire", headers=headers).json()["status"] == "retired"
        assert client.put(resource + "/retire", headers=headers).json()["status"] == "retired"
    with TestClient(app, headers=headers) as client:
        events = client.get(resource + "/audit").json()
        assert [item["event"]["operation"] for item in events] == ["registered", "retired"]
        assert all(item["verified"] for item in events)
        with app.state.storage.engine.begin() as conn:
            conn.execute(artifact_audit.update().values(signature="0" * 64))
        assert client.get(resource + "/audit").status_code == 409
