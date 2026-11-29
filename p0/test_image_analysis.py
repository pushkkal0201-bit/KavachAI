import base64
import io
import shutil
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

import main


def fixture_image(text="Contact person@example.test", size=(920, 160)):
    with Image.new("RGB", size, "white") as image, io.BytesIO() as output:
        ImageDraw.Draw(image).text((30, 53), text, font=ImageFont.load_default(size=44), fill="black")
        metadata = image.getexif()
        metadata[270] = "synthetic metadata omitted from the report"
        image.save(output, "PNG", exif=metadata)
        return {"data": base64.b64encode(output.getvalue()).decode()}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'images.db'}")
    monkeypatch.setenv("KAVACH_IMAGE_MODEL_PATH", str(tmp_path))
    monkeypatch.setattr(main, "load_image_scorer", lambda *_: lambda _: {"sample": 0.9, "other": 0.1})
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(main.app) as client:
        yield client


def test_image_batch_metadata_duplicates_and_durable_review(api):
    path = "/v1/media/image"
    image = fixture_image()
    response = api.post(f"{path}/analyze/batch", json={"items": [image, image]})
    assert response.status_code == 201
    first, second = response.json()
    assert first["duplicate"] is None
    assert second["duplicate"] == {"id": first["id"], "distance": 0}
    assert first["metadata"]["has_exif"]
    assert first["metadata"]["width"] == 920
    assert first["classifier_coverage"] == "classifier"
    assert first["top_score"] == 0.9
    assert "synthetic metadata omitted" not in response.text
    assert "person@example.test" not in response.text
    assert api.get(f"{path}/observations/{first['id']}").json() == first
    review = api.get(f"/v1/reviews/{first['review_id']}").json()
    assert review["content_ref"] == str(UUID(first["id"]))
    assert first["decision"] == "REVIEW"


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is optional")
def test_real_ocr_routes_text_to_moderation(api):
    response = api.post("/v1/media/image/analyze", json=fixture_image())
    assert response.status_code == 201
    result = response.json()
    assert result["ocr_coverage"] == "heuristics"
    assert result["ocr_moderation"]["signals"] == ["possible_email"]
    assert result["ocr_characters"] >= 20
