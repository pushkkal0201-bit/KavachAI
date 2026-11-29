from fastapi.testclient import TestClient

from main import app


def test_dashboard_pages_and_same_origin_assets():
    with TestClient(app) as client:
        assert client.get("/dashboard").url.path == "/dashboard/"
        page = client.get("/dashboard/")
        assert page.status_code == 200
        assert "Human review queue" in page.text
        assert "styles.css" in page.text and "app.js" in page.text
        assert "default-src 'self'" in page.text
        script = client.get("/dashboard/app.js")
        assert script.status_code == 200
        assert "/v1/reviews" in script.text and "/v1/jobs/" in script.text
        assert client.get("/dashboard/styles.css").status_code == 200
