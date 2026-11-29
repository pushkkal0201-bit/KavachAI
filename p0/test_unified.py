import json
from uuid import UUID

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

import main
from audio import AudioAssessment, Finding
from core import TextClassifier
from storage import jobs


def test_passport_preserves_provenance_and_replays_after_policy_change(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'decisions.db'}")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    monkeypatch.setenv("KAVACH_MODEL_VERSION", "test-text-v1")
    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(
        lambda _: [{"label": "toxic", "score": 0.2}],
    ))
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(main.app) as client:
        policy = client.post("/v1/policies", json={
            "weights": {"possible_email": 50}, "escalation_threshold": 25,
        }).json()
        assert client.put(f"/v1/policies/{policy['id']}/activate").status_code == 200
        audio_id = main.app.state.queue.submit("fixture", "audio")
        audio = AudioAssessment(
            revision="a" * 40, manifest_digest="b" * 64, language="en",
            language_confidence=0.90, duration_seconds=1, coverage="speech",
            text_model_version="test-speech-text-v1",
            segments=[{"start": 0, "end": 1, "text": "This transcript is private."}],
            findings=[Finding(
                start=0, end=1, coverage="classifier",
                moderation=TextClassifier(lambda _: [{"label": "toxicity", "score": 0.8}]).classify("fixture"),
            )],
        ).model_dump(mode="json")
        with main.app.state.storage.engine.begin() as conn:
            conn.execute(jobs.update().where(jobs.c.id == audio_id).values(status="succeeded", result=audio))
        response = client.post("/v1/decisions", json={
            "text": "A synthetic message",
            "audio_job_id": audio_id,
            "video_job_id": "b" * 32,
            "image": {"data": "abcd"},
            "guardrail": {"text": "Demo contact person@example.test", "stage": "output"},
            "privacy_text": "Demo contact person@example.test",
            "aggregation": {"weights": {"text": 3}},
        })
        assert response.status_code == 201
        record = response.json()
        assessment = record["assessment"]
        assert assessment["decision"] == "REVIEW"
        assert assessment["policy"]["priority"] == "escalated"
        assert assessment["categories"]["toxicity"] == {
            "score": 0.35000000000000003,
            "contributions": {"text": 0.2, "audio": 0.8},
            "disagreement": True,
        }
        assert {item["source"] for item in record["evidence"]} == {
            "text", "audio", "video", "image", "guardrail", "privacy",
        }
        assert "video: unavailable coverage" in assessment["uncertainties"]
        assert "image: unavailable coverage" in assessment["uncertainties"]
        assert "person@example.test" not in json.dumps(record)
        assert "This transcript is private." not in json.dumps(record)
        review = client.get(f"/v1/reviews/{record['review_id']}").json()
        assert review["content_ref"] == str(UUID(record["id"])) and review["status"] == "open"
        replacement = client.post("/v1/policies", json={
            "weights": {"possible_email": 0}, "escalation_threshold": 25,
        }).json()
        assert client.put(f"/v1/policies/{replacement['id']}/activate").status_code == 200
        with main.app.state.storage.engine.begin() as conn:
            conn.execute(jobs.delete())

    with TestClient(main.app) as client:
        path = f"/v1/decisions/{record['id']}"
        assert client.get(path).json() == record
        assert client.get("/v1/decisions").json() == [record]
        assert client.post(f"{path}/replay").json() == assessment


def test_decision_requires_a_source_and_missing_jobs_route_to_review(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'missing.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(main.app) as client:
        assert client.post("/v1/decisions", json={}).status_code == 422
        assert client.post("/v1/decisions", json={"text": "  "}).status_code == 422
        record = client.post("/v1/decisions", json={"audio_job_id": "a" * 32}).json()
        assert record["assessment"]["decision"] == "REVIEW"
        assert record["assessment"]["categories"] == {}
        assert record["evidence"][0]["coverage"] == "unavailable"


def test_ed25519_rotation_and_tamper_detection(tmp_path, monkeypatch):
    import pytest

    keys = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    serialization = pytest.importorskip("cryptography.hazmat.primitives.serialization")
    from storage import decisions

    trusted = tmp_path / "trusted"
    trusted.mkdir()

    def generate(name):
        private = keys.Ed25519PrivateKey.generate()
        path = tmp_path / f"{name}.pem"
        path.write_bytes(private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        ))
        (trusted / f"{name}.pem").write_bytes(private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
        ))
        return path

    first, second = generate("first"), generate("second")
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'signed.db'}")
    monkeypatch.setenv("KAVACH_DECISION_SIGNING_KEY_PATH", str(first))
    monkeypatch.setenv("KAVACH_DECISION_VERIFICATION_KEYS_PATH", str(trusted))
    command.upgrade(Config("alembic.ini"), "head")

    with TestClient(main.app) as client:
        record = client.post("/v1/decisions", json={"text": "Synthetic garden"}).json()
        path = f"/v1/decisions/{record['id']}/verify"
        graph_path = f"/v1/decisions/{record['id']}/graph"
        assert client.get(path).json()["status"] == "verified"
        # Simulate an older passport produced before actor provenance was added.
        record.pop("actor")
        record.pop("text_deployment")
        record["signature"] = main.app.state.decision_signer.sign(record).model_dump(mode="json")
        with main.app.state.storage.engine.begin() as conn:
            conn.execute(decisions.update().where(decisions.c.id == record["id"]).values(record=record))
        assert client.get(f"/v1/decisions/{record['id']}").json() == record
        assert client.get(graph_path).raise_for_status().json()["signature_status"] == "verified"
    monkeypatch.setenv("KAVACH_DECISION_SIGNING_KEY_PATH", str(second))
    with TestClient(main.app) as client:
        rotated = client.post("/v1/decisions", json={"text": "Synthetic river"}).json()
        assert rotated["signature"]["key_id"] != record["signature"]["key_id"]
        assert client.get(f"/v1/decisions/{rotated['id']}/verify").json()["status"] == "verified"
        assert client.get(path).json()["status"] == "verified"

        record["assessment"]["uncertainties"] = []
        with main.app.state.storage.engine.begin() as conn:
            conn.execute(decisions.update().where(decisions.c.id == record["id"]).values(record=record))
        assert client.get(path).json()["status"] == "invalid"
        assert client.get(graph_path).status_code == 409
