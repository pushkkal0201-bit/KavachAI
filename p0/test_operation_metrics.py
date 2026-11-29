from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app


def test_queue_and_reviews_use_live_database_counts(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'operations.db'}")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        assert client.post("/v1/jobs", json={"text": "Synthetic queue fixture"}).status_code == 202
        assert client.post("/v1/reviews", json={
            "category": "moderation", "content_ref": str(uuid4()),
        }).status_code == 201
        summary = client.get("/v1/operations").json()
        assert summary["open_reviews"] == 1
        assert not summary["worker_enabled"]
        assert {"modality": "text", "state": "queued", "count": 1} in summary["queue"]
        metrics = client.get("/metrics/").text
        assert 'kavach_queue_jobs{modality="text",state="queued"} 1.0' in metrics
        assert "kavach_open_reviews 1.0" in metrics
