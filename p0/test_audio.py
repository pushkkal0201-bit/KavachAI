import asyncio
import base64
import hashlib
import io
import sys
import time
import wave

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

import audio
import main
from audio_model import AudioModelManifest, Segment, Transcript
from config import Settings
from core import TextClassifier
from jobs import JobQueue
from storage import Storage, jobs


def pcm(seconds=1):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as sink:
        sink.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        sink.writeframes(bytes(16000 * seconds))
    return buffer.getvalue()


def request_body(data):
    return {"data": base64.b64encode(data).decode("ascii")}


@pytest.fixture
def configured_audio(tmp_path, monkeypatch):
    model = tmp_path / "speech"
    model.mkdir()
    names = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")
    files = {}
    for name in names:
        (model / name).write_bytes(name.encode())
        files[name] = hashlib.sha256(name.encode()).hexdigest()
    manifest = AudioModelManifest(revision="a" * 40, files=files)
    pin = tmp_path / "manifest.json"
    pin.write_text(manifest.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'audio.db'}")
    monkeypatch.setenv("KAVACH_AUDIO_MODEL_PATH", str(model))
    monkeypatch.setenv("KAVACH_AUDIO_MODEL_MANIFEST", str(pin))
    monkeypatch.setenv("KAVACH_AUDIO_JOB_CAPACITY", "1")
    monkeypatch.setattr(main, "find_spec", lambda _: object())
    command.upgrade(Config("alembic.ini"), "head")
    return model, manifest


def test_integrity_failure_disables_submission(configured_audio):
    model, manifest = configured_audio
    manifest.verify(model)
    (model / "tokenizer.json").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="digest mismatch"):
        manifest.verify(model)
    with TestClient(main.app) as client:
        response = client.post("/v1/media/audio/jobs", json=request_body(pcm()))
        assert response.status_code == 503


def test_audio_job_persists_and_moderates_timestamps_across_restarts(configured_audio, monkeypatch):
    _, manifest = configured_audio
    path = "/v1/media/audio/jobs"
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    with TestClient(main.app) as client:
        assert client.post(path, json=request_body(pcm(61))).status_code == 413
        assert client.post(path, json=request_body(pcm()[:-2])).status_code == 422
        response = client.post(path, json=request_body(pcm()))
        assert response.status_code == 202
        ident = response.json()["id"]
        assert client.get(f"/v1/jobs/{ident}").status_code == 404
        assert client.post(f"/v1/jobs/{ident}/cancel").status_code == 404
        assert client.post(path, json=request_body(pcm())).status_code == 429
        assert client.get(f"{path}/{ident}").json()["status"] == "queued"

    async def transcript(*_):
        return Transcript(
            revision=manifest.revision, manifest_digest=manifest.digest,
            language="en", language_confidence=0.98,
            segments=[Segment(start=0.2, end=0.9, text="For the demo, use person@example.test.")],
        )

    monkeypatch.setattr(audio, "transcribe", transcript)
    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(
        lambda _: [{"label": "risk", "score": 0.2}],
    ))
    monkeypatch.setenv("KAVACH_JOB_WORKER", "true")
    with TestClient(main.app) as client:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = client.get(f"{path}/{ident}").json()
            if job["status"] == "succeeded":
                break
            time.sleep(0.025)
        assert job["status"] == "succeeded"
        result = job["result"]
        assert result["decision"] == "REVIEW"
        assert result["language"] == "en"
        assert result["findings"][0]["start"] == 0.2
        assert result["findings"][0]["end"] == 0.9
        assert result["findings"][0]["coverage"] == "classifier"
        assert result["findings"][0]["moderation"]["scores"] == {"risk": 0.2}
        assert result["findings"][0]["moderation"]["signals"] == ["possible_email"]
        with main.app.state.storage.engine.connect() as conn:
            assert conn.scalar(jobs.select().with_only_columns(jobs.c.payload)) is None


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "cancel"])
def test_speech_child_is_terminated(configured_audio, tmp_path, cancel):
    settings = Settings()
    storage = Storage(settings)
    queue = JobQueue(storage.engine, settings)
    ident = queue.submit("fixture", "audio")
    claim = queue.claim("audio")
    assert claim is not None
    pid_file = tmp_path / "child-started"
    marker = tmp_path / "child-finished"
    code = (
        "from pathlib import Path; import sys, time; "
        "Path(sys.argv[1]).touch(); time.sleep(3); Path(sys.argv[2]).touch()"
    )

    async def process():
        stop = asyncio.Event()
        command = [sys.executable, "-c", code, str(pid_file), str(marker)]
        async with asyncio.timeout(2):
            task = asyncio.create_task(audio.transcribe(command, b"", queue, claim, stop))
            while not pid_file.exists():
                await asyncio.sleep(0.01)
            if cancel:
                assert queue.change(ident, "cancel", "audio")
                assert await task is None
            else:
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(task, 0.05)
            assert task.done()

    try:
        asyncio.run(process())
        assert not marker.exists()
    finally:
        storage.close()


def test_migration_preserves_an_existing_text_job(configured_audio):
    config = Config("alembic.ini")
    command.downgrade(config, "0005_model_artifacts")
    storage = Storage(Settings())
    try:
        with storage.engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO moderation_jobs (id, status, payload, attempts, available_at, expires_at)"
                " VALUES ('legacy', 'queued', 'example', 0, 0, 4102444800)"
            )
        command.upgrade(config, "head")
        queue = JobQueue(storage.engine, Settings())
        assert queue.claim("audio") is None
        legacy = queue.claim()
        assert legacy is not None and legacy.text == "example"
    finally:
        storage.close()
