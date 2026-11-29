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


def test_configured_languages_load_separate_advisory_models(tmp_path, monkeypatch):
    import main
    from config import Settings

    path = tmp_path / "routes.json"
    path.write_text('{"es": "model-es", "fr": "model-fr"}', encoding="utf-8")
    monkeypatch.setattr(main, "load_local_classifier", lambda name, device: lambda _: [
        {"label": name, "score": 0.25},
    ])
    primary = TextClassifier(lambda _: [{"label": "primary", "score": 0.2}])
    routes = main.language_routes(Settings(language_models_path=str(path)), primary)
    assert set(routes) == {"en", "es", "fr"}
    assert routes["es"].classify("Una frase de ejemplo")["scores"] == {"model-es": 0.25}
    assert routes["fr"].classify("Une phrase de test")["scores"] == {"model-fr": 0.25}
