import shutil
import subprocess
import time

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

import main
from video import MAX_SUBTITLE_BYTES, subtitle_cues
from video_smoke import submit_and_wait, synthetic_video


def test_subtitle_bounds():
    assert subtitle_cues(b"WEBVTT\n\n00:00.500 --> 00:01.500\nNew garden", 2) == [(0.5, 1.5, "New garden")]
    with pytest.raises(ValueError):
        subtitle_cues(b"WEBVTT\n\n00:00.500 --> 00:06.500\nNew garden", 2)
    with pytest.raises(ValueError):
        subtitle_cues(b"x" * MAX_SUBTITLE_BYTES, 2)


def test_actual_ffmpeg_extraction_and_advisory_coverage(tmp_path, monkeypatch):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg is optional")
    filters = subprocess.run([ffmpeg, "-filters"], capture_output=True, timeout=5, check=True)
    if b"flite" not in filters.stdout:
        pytest.skip("Fixture needs the FFmpeg libflite filter")
    clip = synthetic_video(tmp_path, ffmpeg)
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'video.db'}")
    monkeypatch.setenv("KAVACH_IMAGE_MODEL_PATH", str(tmp_path))
    monkeypatch.setenv("KAVACH_VIDEO_SAMPLE_SECONDS", "1")
    command.upgrade(Config("alembic.ini"), "head")

    def score(image):
        assert image.size == (224, 224)
        colors = [image.getpixel((x, 100)) for x in range(224)]
        assert any(blue > red for red, _, blue in colors)
        return {"normal": 0.8, "risk": 0.2}

    monkeypatch.setattr(main, "load_image_scorer", lambda *_: score)
    with TestClient(main.app) as client:
        path = "/v1/media/video/jobs"
        job = submit_and_wait(client, path, clip, time.monotonic() + 15)
        assert job["status"] == "succeeded"
        assert client.get(f"/v1/jobs/{job['id']}").status_code == 404
        result = job["result"]
        assert result["decision"] == "REVIEW"
        assert result["coverage"] == {"frames": "sampled", "audio": "unavailable", "subtitles": "heuristics"}
        assert [frame["timestamp"] for frame in result["frames"]] == [0, 1, 2, 3, 4]
        assert result["scores"] == {"image.normal": 0.8, "image.risk": 0.2}
        assert result["signals"] == ["possible_email"]
        assert result["subtitles"][0]["end"] == 3
