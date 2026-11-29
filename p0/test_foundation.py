import asyncio
import threading

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest

from config import Settings
from core import TextClassifier
from inference import Inference
from main import app


def test_migration_controls_readiness(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    config = Config("alembic.ini")
    with TestClient(app) as client:
        assert client.get("/live").status_code == 200
        assert client.get("/ready").status_code == 503
        command.upgrade(config, "head")
        assert client.get("/ready").json()["checks"] == {"database": "ok", "redis": "disabled"}
        command.downgrade(config, "base")
        assert client.get("/ready").status_code == 503


def test_validation_does_not_echo_submitted_text():
    value = "private-test-value" * 300
    with TestClient(app) as client:
        response = client.post("/v1/moderate", json={"text": value})
        assert response.status_code == 422
        assert "private-test-value" not in response.text


def test_wrong_database_driver():
    with pytest.raises(ValueError, match="Expected sqlite"):
        Settings(database_url="mysql://localhost/db")


def test_timeout_does_not_release_running_worker():
    release = threading.Event()

    def slow(_):
        release.wait(2)
        return [{"label": "risk", "score": 0.1}]

    async def exercise():
        inference = Inference(TextClassifier(slow), Settings(inference_timeout=0.02))
        try:
            result = await inference.classify("sample")
            assert result["decision"] == "REVIEW"
            assert result["reason"] == "Inference timed out"
            assert (await inference.classify("another example"))["reason"] == "Inference capacity unavailable"
        finally:
            release.set()
            inference.close()

    asyncio.run(exercise())


def test_bad_optional_redis_configuration_does_not_stop_moderation(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'optional.db'}")
    monkeypatch.setenv("KAVACH_REDIS_URL", "redis://localhost:not-a-port/0")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["checks"]["redis"] == "unavailable"
        response = client.post("/v1/moderate", json={"text": "Benign fallback example"})
        assert response.json()["decision"] == "REVIEW"
        assert response.headers["cache-control"] == "no-store"
