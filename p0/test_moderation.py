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
    monkeypatch.setattr(main, "classifier", TextClassifier(lambda _: [{"label":"risk","score":0.9}], POLICY))
    client = TestClient(main.app)
    for route in ("/v1/moderate", "/v1/classify"):
        assert client.post(route, json={"text":"test"}).json()["decision"] == "BLOCK"
        assert client.post(route, json={"text":"  "}).status_code == 422
    assert client.get("/v1/status").json()["model_loaded"]
    assert "kavach_moderation_decisions_total" in client.get("/metrics/").text
