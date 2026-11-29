import base64
import io
import shutil
import subprocess
import wave

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from main import app


def encoded(data):
    return {"data": base64.b64encode(data).decode()}


def test_image_and_audio_advisory_intake():
    image = io.BytesIO()
    Image.new("RGB", (4, 8), "purple").save(image, "PNG")
    audio = io.BytesIO()
    with wave.open(audio, "wb") as pcm:
        pcm.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        pcm.writeframes(bytes(16000))

    with TestClient(app) as client:
        result = client.post("/v1/media/image", json=encoded(image.getvalue())).json()
        assert result == {
            "decision": "REVIEW", "coverage": "structure",
            "metadata": {"format": "PNG", "width": 4, "height": 8},
        }
        assert client.post("/v1/media/image", json=encoded(b"invalid png")).status_code == 422
        result = client.post("/v1/media/audio", json=encoded(audio.getvalue())).json()
        assert result["decision"] == "REVIEW"
        assert result["metadata"]["duration_seconds"] == 1
        assert client.post("/v1/media/audio", json=encoded(audio.getvalue()[:-4])).status_code == 422


def test_video_probes_actual_synthetic_fixture(monkeypatch):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("ffmpeg and ffprobe are optional")
    fixture = subprocess.run(
        [ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=purple:s=32x24:d=0.2",
         "-c:v", "mpeg4", "-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "pipe:1"],
        capture_output=True, check=True, timeout=10,
    ).stdout
    with TestClient(app) as client:
        result = client.post("/v1/media/video", json=encoded(fixture)).json()
        assert result["decision"] == "REVIEW"
        assert result["metadata"] == {"format": "mov", "width": 32, "height": 24}
        monkeypatch.setattr(shutil, "which", lambda _: None)
        result = client.post("/v1/media/video", json=encoded(fixture)).json()
        assert result["coverage"] == "unavailable"


def test_contact_redaction():
    with TestClient(app) as client:
        result = client.post("/v1/privacy/redact", json={
            "text": "Send to fixture@example.test or +1 202-555-0134 for the example.",
        })
        assert result.json() == {
            "text": "Send to [EMAIL] or [PHONE] for the example.",
            "counts": {"email": 1, "phone": 1},
        }


def test_image_moderation_reports_classifier_coverage_only_when_scored(monkeypatch, tmp_path):
    import main

    image = io.BytesIO()
    Image.new("RGB", (4, 8), "purple").save(image, "PNG")
    body = encoded(image.getvalue())
    path = "/v1/media/image/moderate"
    with TestClient(app) as client:
        result = client.post(path, json=body).raise_for_status().json()
        assert result["coverage"] == "unavailable"
        assert result["scores"] == {}

    def score(fixture):
        assert fixture.size == (4, 8)
        return {"normal": 0.8, "nsfw": 0.2}

    monkeypatch.setenv("KAVACH_IMAGE_MODEL_PATH", str(tmp_path))
    monkeypatch.setattr(main, "load_image_scorer", lambda *_: score)
    with TestClient(app) as client:
        result = client.post(path, json=body).raise_for_status().json()
        assert result["coverage"] == "classifier"
        assert result["decision"] == "REVIEW"
        assert result["scores"] == {"normal": 0.8, "nsfw": 0.2}
        assert client.post(path, json=encoded(b"invalid png")).status_code == 422
