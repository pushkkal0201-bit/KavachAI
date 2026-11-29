"""Exercise a configured local checkpoint on benign text without policy calibration."""

import os

from fastapi.testclient import TestClient

from main import app


def main() -> None:
    if not os.environ.get("KAVACH_MODEL_PATH") or os.environ.get("KAVACH_POLICY_PATH"):
        raise SystemExit("Set KAVACH_MODEL_PATH and unset KAVACH_POLICY_PATH")
    expected = {"toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"}
    with TestClient(app) as client:
        assert client.get("/v1/status").json() == {"model_loaded": True, "policy_configured": False}
        response = client.post("/v1/moderate", json={"text": "Thanks for sharing the meeting notes."})
        response.raise_for_status()
        result = response.json()
        assert set(result["scores"]) == expected, result["reason"]
        assert result["decision"] == "REVIEW"
        assert result["reason"] == "Policy calibration required"
    print("Local toxic-bert checkpoint returned all six labels and routed to REVIEW.")


if __name__ == "__main__":
    main()
