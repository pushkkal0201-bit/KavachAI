from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app


def test_review_queue_persists_and_prevents_conflicting_resolution(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'reviews.db'}")
    monkeypatch.setenv("API_KEY", "synthetic-test-key")
    command.upgrade(Config("alembic.ini"), "head")
    headers = {"X-API-Key": "synthetic-test-key"}
    with TestClient(app) as client:
        assert client.get("/v1/reviews").status_code == 401
        response = client.post("/v1/reviews", headers=headers, json={
            "content_ref": str(uuid4()), "category": "moderation",
        })
        assert response.status_code == 201
        ident = response.json()["id"]
    with TestClient(app, headers=headers) as client:
        assert client.get("/v1/reviews").json()[0]["id"] == ident
        path = f"/v1/reviews/{ident}"
        resolution = client.post(path + "/resolve", json={"status": "approved"})
        assert resolution.json()["status"] == "approved"
        assert client.post(path + "/resolve", json={"status": "approved"}).json() == resolution.json()
        assert client.post(path + "/resolve", json={"status": "rejected"}).status_code == 409
        assert client.get(path).json() == resolution.json()
        assert client.get("/v1/reviews").json() == []
