from concurrent.futures import ThreadPoolExecutor

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from config import Settings
from core import TextClassifier
from jobs import JobQueue, QueueFull
from main import app
from storage import Storage, jobs


def test_job_api_and_durable_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.db'}")
    monkeypatch.setenv("KAVACH_JOB_CAPACITY", "1")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        first = client.post("/v1/jobs", json={"text": "Example one"})
        assert first.status_code == 202
        ident = first.json()["id"]
        assert client.get(f"/v1/jobs/{ident}").json()["status"] == "queued"
        assert client.post("/v1/jobs", json={"text": "Example two"}).status_code == 429
        assert client.post(f"/v1/jobs/{ident}/retry").status_code == 409
        assert client.post(f"/v1/jobs/{ident}/cancel").status_code == 204
        assert client.post(f"/v1/jobs/{ident}/cancel").status_code == 204
        second = client.post("/v1/jobs", json={"text": "Example two"}).json()["id"]

    import time

    monkeypatch.setenv("KAVACH_JOB_WORKER", "true")
    with TestClient(app) as client:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get(f"/v1/jobs/{second}").json()
            if status["status"] == "succeeded":
                break
            time.sleep(0.025)
        assert status["status"] == "succeeded"
        assert status["result"]["decision"] == "REVIEW"
        assert "Example two" not in str(status)
        with app.state.storage.engine.connect() as conn:
            assert all(row.payload is None for row in conn.execute(jobs.select()))


def test_recovery_and_concurrent_admission(tmp_path, monkeypatch):
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'recovery.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(job_capacity=1, job_attempts=2)
    storage = Storage(settings)
    queue = JobQueue(storage.engine, settings)

    def submit():
        try:
            return queue.submit("Benign synthetic fixture")
        except QueueFull:
            return None

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            admitted = [ident for ident in pool.map(lambda _: submit(), range(8)) if ident]
        assert len(admitted) == 1
        ident = admitted[0]
        old = queue.claim()
        assert old is not None
        with storage.engine.begin() as conn:
            conn.execute(jobs.update().where(jobs.c.id == ident).values(lease_until=0))
        recovered = queue.claim()
        assert recovered is not None and recovered.id == old.id and recovered.attempts == 2
        queue.finish(old, TextClassifier.review("test", "stale"))
        assert queue.status(ident)["status"] == "running"
        queue.finish(recovered, None)
        assert queue.status(ident)["status"] == "failed"
        assert queue.change(ident, "retry")
        claim = queue.claim()
        assert claim is not None and claim.attempts == 1
        assert queue.change(ident, "cancel")
        queue.finish(claim, TextClassifier.review("test", "cancelled claim"))
        assert queue.status(ident)["status"] == "cancelled"
    finally:
        storage.close()


def test_graceful_shutdown_finishes_an_active_job(tmp_path, monkeypatch):
    import threading

    import main

    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'shutdown.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    started = threading.Event()
    release = threading.Event()

    def slow_classifier(_):
        started.set()
        release.wait(3)
        return [{"label": "risk", "score": 0.25}]

    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(slow_classifier))
    timer = threading.Timer(3, release.set)
    timer.start()
    try:
        with TestClient(app) as client:
            ident = client.post("/v1/jobs", json={"text": "Benign shutdown fixture"}).json()["id"]
            assert started.wait(2)
            assert client.get(f"/v1/jobs/{ident}").json()["status"] == "running"
            release.set()
        storage = Storage(Settings())
        try:
            status = JobQueue(storage.engine, Settings()).status(ident)
            assert status is not None and status["status"] == "succeeded"
        finally:
            storage.close()
    finally:
        timer.cancel()
