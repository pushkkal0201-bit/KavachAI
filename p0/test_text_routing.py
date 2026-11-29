from fastapi.testclient import TestClient

from core import TextClassifier
from main import app
from text_routing import TextRouter


def test_context_route_does_not_fall_back_to_wrong_language():
    class Detector:
        def detect(self, content):
            return "en" if content == "English example" else "es"

    classifier = TextClassifier(lambda _: [{"label": "risk", "score": 0.1}])
    with TestClient(app) as client:
        app.state.router = TextRouter(Detector(), {"en": classifier})
        response = client.post("/v1/moderate/context", json={
            "text": "English example", "context": ["fixture@example.test"],
        })
        assert response.status_code == 200
        assert response.json()["decision"] == "REVIEW"
        assert response.json()["language"] == "en"
        assert response.json()["scores"] == {"risk": 0.1}
        assert response.json()["signals"] == ["possible_email"]
        assert "fixture@example.test" not in response.text
        response = client.post("/v1/moderate/context", json={"text": "Ejemplo español"})
        assert response.json()["language"] == "es"
        assert response.json()["scores"] == {}
