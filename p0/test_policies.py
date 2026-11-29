from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app


def test_policy_version_activation_rollback_and_decision_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'policies.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    payload = {"signals": ["role_marker", "role_marker", "possible_phone"]}
    with TestClient(app) as client:
        assert client.post("/v1/risk/assess", json=payload).json()["policy_id"] is None
        first = client.post("/v1/policies", json={
            "weights": {"role_marker": 4}, "escalation_threshold": 5,
        }).json()["id"]
        second = client.post("/v1/policies", json={
            "weights": {"role_marker": 12}, "escalation_threshold": 5,
        }).json()["id"]
        assert client.put(f"/v1/policies/{second}/activate").status_code == 200
        escalated = client.post("/v1/risk/assess", json=payload).json()
        assert escalated == {
            "decision": "REVIEW", "policy_id": second, "priority": "escalated", "score": 12,
            "contributions": {"possible_phone": 0, "role_marker": 12},
        }
    with TestClient(app) as client:
        assert client.post("/v1/risk/assess", json=payload).json() == escalated
        assert client.put(f"/v1/policies/{first}/activate").status_code == 200
        standard = client.post("/v1/risk/assess", json=payload).json()
        assert standard["priority"] == "standard" and standard["policy_id"] == first
        assert client.post("/v1/risk/assess", json={**payload, "policy_id": second}).json() == escalated
