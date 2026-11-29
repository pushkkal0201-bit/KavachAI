"""Run the pinned Tiny speech checkpoint through the API on synthetic speech."""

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


def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        wav = directory / "synthetic.wav"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "flite=text='The garden has yellow flowers. We will water the plants tomorrow.':voice=slt",
            "-ar", "16000", "-ac", "1", str(wav),
        ], timeout=15, check=True)
        os.environ["KAVACH_DATABASE_URL"] = f"sqlite:///{(directory / 'smoke.db').as_posix()}"
        command.upgrade(Config("alembic.ini"), "head")
        path = "/v1/media/audio/jobs"
        with TestClient(app) as client:
            started = time.monotonic()
            response = client.post(path, json={"data": base64.b64encode(wav.read_bytes()).decode()})
            response.raise_for_status()
            ident = response.json()["id"]
            while time.monotonic() - started < 90:
                job = client.get(f"{path}/{ident}").json()
                if job["status"] in {"succeeded", "failed", "cancelled"}:
                    break
                time.sleep(0.1)
            elapsed = time.monotonic() - started
            assert job["status"] == "succeeded", job["status"]
            result = job["result"]
            assert result["language"] == "en"
            assert result["coverage"] == "speech" and result["decision"] == "REVIEW"
            transcript = " ".join(segment["text"] for segment in result["segments"]).lower()
            assert "garden" in transcript and "flowers" in transcript
            assert result["findings"][0]["end"] > result["findings"][0]["start"]
            print(json.dumps({"job_wall_seconds": round(elapsed, 3), "result": result}, indent=2))


if __name__ == "__main__":
    main()
