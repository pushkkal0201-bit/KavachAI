import math
import pytest
from fastapi.testclient import TestClient
import main
from core import TextClassifier


def test_moderate_returns_all_scores_without_automated_decision(monkeypatch):
    monkeypatch.setattr(main, "classifier", TextClassifier(lambda text: {"toxic": .91, "insult": .86}))
    client = TestClient(main.app)
    result = client.post("/v1/moderate", json={"text": "example"}).json()
    assert result["decision"] == "REVIEW"
    assert result["scores"] == {"toxic": .91, "insult": .86}
    assert result["calibrated"] is False
    assert client.post("/v1/classify", json={"text": "example"}).json() == result


@pytest.mark.parametrize("scores", [{"toxic": math.nan}, {"toxic": -1}, {"toxic": 1.1}, {"toxic": True}, {"toxic": "0.4"}, {}, {"": .5}])
def test_invalid_scores_are_not_returned(scores):
    result = TextClassifier(lambda text: scores).classify("example")
    assert result["decision"] == "REVIEW"
    assert result["scores"] == {}
    assert result["reason"] == "Invalid model scores"


def test_inference_failure_is_review_without_sensitive_error():
    def fail(text):
        raise RuntimeError("private input: " + text)
    result = TextClassifier(fail).classify("example")
    assert result["decision"] == "REVIEW"
    assert result["scores"] == {}
    assert result["reason"] == "Model inference failed"


def test_no_model_reports_not_configured():
    result = TextClassifier().classify("example")
    assert result["decision"] == "REVIEW"
    assert result["scores"] == {}
    assert result["calibrated"] is False


def test_local_adapter_startup_uses_configured_model(monkeypatch):
    monkeypatch.setenv("KAVACH_MODEL_PATH", "/example/local/model")
    monkeypatch.setattr(main, "load_local_classifier", lambda path: lambda text: {"toxic": .25} if path == "/example/local/model" else {})
    with TestClient(main.app) as client:
        assert client.post("/v1/moderate", json={"text": "example"}).json()["scores"] == {"toxic": .25}
    assert main.classifier.classify("example")["scores"] == {}
