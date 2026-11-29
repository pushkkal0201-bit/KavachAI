"""Generate a non-graphic clip and exercise the durable video API."""

import base64
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app


def synthetic_video(directory: Path, ffmpeg: str = "ffmpeg") -> Path:
    srt = directory / "captions.srt"
    srt.write_text(
        "1\n00:00:00,500 --> 00:00:03,000\nDemo contact person@example.test\n",
        encoding="utf-8",
    )
    clip = directory / "garden.mp4"
    subprocess.run([
        ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=skyblue:s=320x240:r=10:d=5",
        "-f", "lavfi", "-i",
        "flite=text='The garden has yellow flowers. We will water the plants tomorrow.':voice=slt",
        "-i", str(srt), "-vf", "drawbox=x=0:y=160:w=320:h=80:color=green:t=fill",
        "-c:v", "mpeg4", "-c:a", "aac", "-c:s", "mov_text", "-movflags", "+faststart", str(clip),
    ], timeout=15, check=True)
    return clip


def submit_and_wait(client: TestClient, path: str, clip: Path, deadline: float) -> dict:
    submission = client.post(path, json={"data": base64.b64encode(clip.read_bytes()).decode()})
    submission.raise_for_status()
    ident = submission.json()["id"]
    while time.monotonic() < deadline:
        job = client.get(f"{path}/{ident}").json()
        if job["status"] in {"succeeded", "failed", "cancelled"}:
            return job
        time.sleep(0.1)
    raise TimeoutError("Video job did not reach a terminal state")


def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        clip = synthetic_video(directory)
        os.environ["KAVACH_DATABASE_URL"] = f"sqlite:///{(directory / 'video.db').as_posix()}"
        os.environ["KAVACH_VIDEO_SAMPLE_SECONDS"] = "1"
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app) as client:
            started = time.monotonic()
            job = submit_and_wait(client, "/v1/media/video/jobs", clip, started + 90)
            elapsed = time.monotonic() - started
            assert job["status"] == "succeeded", job["status"]
            result = job["result"]
            assert result["decision"] == "REVIEW"
            assert result["coverage"]["frames"] == "sampled", result["coverage"]
            assert len(result["frames"]) >= 2
            assert set(result["frames"][0]["scores"]) == {"normal", "nsfw"}
            assert result["coverage"]["audio"] == "analyzed", result["coverage"]
            assert result["audio"]["language"] == "en"
            assert "garden" in result["audio"]["segments"][0]["text"].lower()
            assert result["subtitles"][0]["start"] == 0.5
            assert "possible_email" in result["signals"]
            print(json.dumps({"job_wall_seconds": round(elapsed, 3), "result": result}, indent=2))


if __name__ == "__main__":
    main()
