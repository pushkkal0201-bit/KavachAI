import pytest
from fastapi.testclient import TestClient
import main
from core import TextClassifier
from intelligence import validate_policy

POLICY = {"calibrated": True, "labels": {"risk": {"review": 0.4, "block": 0.8}}}


@pytest.mark.parametrize("score,expected", [(0.1,"ALLOW"), (0.4,"REVIEW"), (0.8,"BLOCK")])
def test_policy_routes(score, expected):
    model = TextClassifier(lambda _: [{"label":"risk","score":score}], POLICY)
    assert model.classify("Example text")["decision"] == expected


def test_privacy_signal_without_echo():
    model = TextClassifier(lambda _: [{"label":"risk","score":0.1}], POLICY)
    address = "person@example.com"
    result = model.classify(address)
    assert result["decision"] == "REVIEW"
    assert result["signals"] == ["possible_email"]
    assert address not in str(result)


@pytest.mark.parametrize("output", [
    [], [{"label":"other","score":0.1}], [{"label":"risk","score":float("nan")}],
    [{"label":"risk","score":True}], [{"label":"risk","score":0.1},{"label":"risk","score":0.2}]
])
def test_bad_outputs_review(output):
    assert TextClassifier(lambda _: output, POLICY).classify("test")["decision"] == "REVIEW"


def test_model_exception_review():
    def failed(_):
        raise RuntimeError("internal information")
    result = TextClassifier(failed, POLICY).classify("test")
    assert result["decision"] == "REVIEW"
    assert "internal information" not in str(result)


def test_invalid_policy():
    with pytest.raises(ValueError):
        validate_policy({"calibrated": True, "labels":{"risk":{"review":0.8,"block":0.4}}})


def test_api_routes_and_status(monkeypatch):
    model = TextClassifier(lambda _: [{"label":"risk","score":0.9}], POLICY)
    monkeypatch.setattr(main, "load_classifier", lambda _: model)
    with TestClient(main.app) as client:
        for route in ("/v1/moderate", "/v1/classify"):
            assert client.post(route, json={"text":"test"}).json()["decision"] == "BLOCK"
            assert client.post(route, json={"text":"  "}).status_code == 422
        batch = client.post("/v1/moderate/batch", json={"items": [{"text": "test"}]})
        assert batch.json()[0]["decision"] == "BLOCK"
        assert client.get("/v1/status").json()["model_loaded"]
        assert "kavach_moderation_decisions_total" in client.get("/metrics/").text


def test_label_mapping_conflicts_fail_to_review():
    policy = {**POLICY, "label_map": {"LABEL_0": "risk"}}
    classifier = TextClassifier(lambda _: [{"label": "LABEL_0", "score": 0.9}], policy)
    assert classifier.classify("sample")["matched_labels"] == ["risk"]

    conflicting = TextClassifier(
        lambda _: [{"label": "LABEL_0", "score": 0.9}, {"label": "risk", "score": 0.1}],
        policy,
    )
    assert conflicting.classify("sample")["decision"] == "REVIEW"


def test_local_checkpoint_with_candidate_policy_stays_advisory(tmp_path, monkeypatch):
    import json

    import main
    from config import Settings

    path = tmp_path / "policy.json"
    path.write_text(json.dumps({
        "calibrated": True, "labels": {"risk": {"review": 0.4, "block": 0.8}},
    }), encoding="utf-8")
    monkeypatch.setattr(main, "load_local_classifier", lambda *_: lambda _: [
        {"label": "risk", "score": 0.99}
    ])
    classifier = main.load_classifier(Settings(model_path=str(tmp_path), policy_path=str(path)))
    result = classifier.classify("Benign synthetic fixture")
    assert result["decision"] == "REVIEW"
    assert result["reason"] == "Model enforcement approval required"


def test_configured_checkpoint_digest_gates_api_inference(tmp_path, monkeypatch):
    import hashlib

    import main

    artifact = tmp_path / "model.safetensors"
    artifact.write_bytes(b"synthetic checkpoint fixture")
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    monkeypatch.setenv("KAVACH_MODEL_PATH", str(tmp_path))
    monkeypatch.setenv("KAVACH_MODEL_SHA256", digest)
    loaded = []

    def load(path, device):
        loaded.append(path)
        return lambda _: [{"label": "risk", "score": 0.25}]

    monkeypatch.setattr(main, "load_local_classifier", load)
    with TestClient(main.app) as client:
        assert client.get("/v1/status").json()["model_loaded"]
        assert client.post("/v1/moderate", json={"text": "Hello"}).json()["scores"] == {"risk": 0.25}

    artifact.write_bytes(b"changed fixture")
    with TestClient(main.app) as client:
        assert not client.get("/v1/status").json()["model_loaded"]
        result = client.post("/v1/moderate", json={"text": "Hello"}).json()
        assert result["decision"] == "REVIEW"
        assert result["scores"] == {}
    assert loaded == [str(tmp_path)]
