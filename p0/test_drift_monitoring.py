import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app


def test_drift_references_and_reports_survive_restart(tmp_path, monkeypatch):
    pytest.importorskip("evidently")
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'drift.db'}")
    monkeypatch.setenv("KAVACH_DRIFT_MONITORING", "true")
    command.upgrade(Config("alembic.ini"), "head")
    route = "/v1/drift"
    body = {
        "model_revision": "model-revision", "sampling_protocol": "numeric-v1",
        "prediction": [i / 1000 for i in range(100, 300)],
        "features": {"synthetic_feature": [i / 1000 for i in range(100, 300)]},
    }
    with TestClient(app) as client:
        registered = client.post(f"{route}/references", json={**body, "threshold": 0.08})
        assert registered.status_code == 201
        summary = registered.json()
        assert "prediction" not in summary and summary["threshold"] == 0.08
        compare = f"{route}/references/{summary['id']}/compare"
        wrong_version = client.post(compare, json={**body, "model_revision": "unrelated-model"})
        assert wrong_version.status_code == 409
        assert client.post(compare, json=body).json()["distribution_shift_detected"] is False
        body["features"]["synthetic_feature"] = [value + 0.4 for value in body["prediction"]]
        response = client.post(compare, json=body)
        assert response.status_code == 201
        result = response.json()
        assert result["distribution_shift_detected"] is True
        assert result["results"]["prediction"]["score"] == 0
        assert result["results"]["feature.synthetic_feature"]["status"] == "drift_detected"
        assert 'kavach_drift_reports_total{status="shift"} 1.0' in client.get("/metrics/").text

    with TestClient(app) as client:
        assert client.get(f"{route}/references").json() == [summary]
        reports = client.get(f"{route}/reports", params={"reference_id": summary["id"]}).json()
        assert len(reports) == 2 and reports[0] == result


def test_numeric_monitoring_is_disabled_without_configuration(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'disabled.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        response = client.post("/v1/drift/references", json={
            "model_revision": "model", "sampling_protocol": "fixture", "prediction": [0.2] * 100,
        })
        assert response.status_code == 503
        assert client.get("/v1/drift/references").json() == []
