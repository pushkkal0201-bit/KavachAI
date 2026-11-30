import json

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app
from privacy_engine import purge_expired
from storage import privacy_reports


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'privacy.db'}")
    monkeypatch.setenv("KAVACH_PRIVACY_PSEUDONYM_KEY", "synthetic-only-key-that-is-32-characters")
    command.upgrade(Config("alembic.ini"), "head")


def test_sensitive_offsets_masking_and_minimal_retention(database):
    values = {
        "person": "Alice Example", "address": "12 Sample Street", "email": "person@example.test",
        "phone": "+1 202 555 0147", "ip_address": "2001:db8::1",
        "payment_card": "4111 1111 1111 1111", "iban": "GB82 WEST 1234 5698 7654 32",
        "credential": "synthetic-demo-secret",
    }
    text = (
        f"Name: {values['person']}\nAddress: {values['address']}\n"
        f"Contacts [{values['email']}], [{values['phone']}]\nIP: {values['ip_address']}\n"
        f"Payment: {values['payment_card']}\nAccount: {values['iban']}\n"
        f"API key: {values['credential']}"
    )
    with TestClient(app) as client:
        response = client.post("/v1/privacy/inspect", json={
            "text": text, "mode": "mask", "mask_character": "#", "retain_summary": True,
        })
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["report"]["counts"] == dict.fromkeys(values, 1)
        for entity in result["entities"]:
            start, end = entity["start"], entity["end"]
            assert text[start:end] == values[entity["category"]]
            assert result["text"][start:end] == "#" * (end - start)
        report_path = f"/v1/privacy/reports/{result['report']['id']}"
        stored = client.get(report_path).json()
        assert stored == result["report"]
        assert not any(value in json.dumps(stored) for value in values.values())
        assert client.delete(report_path).status_code == 204
        assert client.get(report_path).status_code == 404


def test_validation_and_pseudonyms(database):
    with TestClient(app) as client:
        body = {"text": "person@example.test and person@example.test", "mode": "pseudonymize"}
        first = client.post("/v1/privacy/inspect", json=body).json()
        assert first["text"].split()[0] == first["text"].split()[-1]
        assert client.post("/v1/privacy/inspect", json=body).json() == first
        result = client.post("/v1/privacy/inspect", json={
            "text": "4111 1111 1111 1112, 999.1.2.3, GB82 WEST 1234 5698 7654 33",
            "categories": ["payment_card", "ip_address", "iban"], "retain_summary": True,
        }).json()
        assert result["entities"] == []
        path = f"/v1/privacy/reports/{result['report']['id']}"
        engine = app.state.storage.engine
        with engine.begin() as conn:
            conn.execute(privacy_reports.update().values(expires_at=0))
        assert client.get(path).status_code == 404
        purge_expired(engine)
        with engine.connect() as conn:
            assert conn.execute(privacy_reports.select()).first() is None


@pytest.mark.parametrize("provider", ["spacy", "presidio"])
def test_optional_local_ner_adapters(database, tmp_path, monkeypatch, provider):
    spacy = pytest.importorskip("spacy")
    if provider == "presidio":
        pytest.importorskip("presidio_analyzer")
    model = spacy.blank("en")
    ruler = model.add_pipe("entity_ruler")
    ruler.add_patterns([{"label": "PERSON", "pattern": "Alice Example"}])
    path = tmp_path / "synthetic-ner"
    model.to_disk(path)
    monkeypatch.setenv("KAVACH_PRIVACY_NER_PATH", str(path))
    monkeypatch.setenv("KAVACH_PRIVACY_NER_PROVIDER", provider)
    with TestClient(app) as client:
        result = client.post("/v1/privacy/inspect", json={"text": "Say hello to Alice Example."}).json()
        assert result["report"]["ner_coverage"] == provider
        assert result["text"] == "Say hello to [PERSON]."
        assert result["entities"][0]["detector"] == provider


def test_minimized_privacy_inventory_pages_and_expiry(database):
    with TestClient(app) as client:
        reports = [client.post("/v1/privacy/inspect", json={
            "text": "Contact person@example.test.", "retain_summary": True,
        }).raise_for_status().json()["report"] for _ in range(3)]
        first = client.get("/v1/privacy/reports", params={"limit": 1}).raise_for_status().json()
        second = client.get("/v1/privacy/reports", params={"cursor": first["next_cursor"]}).raise_for_status().json()
        assert [row["id"] for row in first["items"] + second["items"]] == sorted(row["id"] for row in reports)
        assert second["next_cursor"] is None
        assert "person@example.test" not in json.dumps(first)
        assert first["retention_seconds"] > 0
        assert client.get("/v1/privacy/reports", params={"cursor": "invalid"}).status_code == 422
        with app.state.storage.engine.begin() as conn:
            conn.execute(privacy_reports.update().where(privacy_reports.c.id == reports[0]["id"]).values(expires_at=0))
        assert len(client.get("/v1/privacy/reports").json()["items"]) == 2
