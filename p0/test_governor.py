import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from config import Settings
from inference import Inference
from main import app
from shared_tenants import build_shared_api
from test_authorization import keyfile


def test_persistent_budget_admission_and_tenant_isolation(tmp_path, monkeypatch):
    fixed_time = time()
    monkeypatch.setattr("governor.time", lambda: fixed_time)
    configurations = []
    headers = []
    for index, tenant in enumerate(("budget-a", "budget-b"), start=1):
        path, keys, _ = keyfile(tmp_path, tenant)
        database = os.getenv(f"KAVACH_GOVERNOR_TEST_DATABASE_{index}", f"sqlite:///{tmp_path / (tenant + '.db')}")
        monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
        monkeypatch.setenv("KAVACH_DATABASE_URL", database)
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app):
            pass
        configurations.append(Settings(database_url=database, role_keyfile=str(path),
                                       resource_governor=True, job_worker=False))
        headers.append(keys)

    admin, dev = headers[0]["administrator"], headers[0]["developer"]
    other_admin, other_dev = headers[1]["administrator"], headers[1]["developer"]
    budget = "/v1/resources/budget"
    with TestClient(build_shared_api(configurations)) as api:
        assert api.get(budget, headers=dev).status_code == 403
        assert api.put(budget, headers=admin, json={"active_jobs": 0}).status_code == 422
        assert api.put(budget, headers=admin, json={
            "requests_per_minute": 6, "pending_jobs": 1, "media_body_bytes": 1024,
        }).status_code == 200
        job = api.post("/v1/jobs", headers=dev, json={"text": "Garden"}).raise_for_status().json()
        assert api.post("/v1/jobs", headers=dev, json={"text": "Garden"}).json()["quota"] == "job_capacity"
        assert api.post("/v1/media/image", headers=dev, content=b"x" * 1025).status_code == 413
        assert api.post(f"/v1/jobs/{job['id']}/cancel", headers=other_dev).status_code == 404
        assert api.post(f"/v1/jobs/{job['id']}/cancel", headers=dev).status_code == 204
        assert api.post("/v1/jobs", headers=dev, json={"text": "Garden"}).status_code == 202
        assert api.get("/v1/status", headers=dev).status_code == 200
        exhausted = api.get("/v1/status", headers=dev)
        assert exhausted.status_code == 429 and exhausted.json()["quota"] == "request_rate"
        assert 1 <= int(exhausted.headers["Retry-After"]) <= 60
        assert api.get(budget, headers=admin).json()["rejected_requests"] == 1
        assert api.get("/v1/status", headers=other_dev).status_code == 200
        assert api.get(budget, headers=other_admin).json()["budget"]["pending_jobs"] == 100

    with TestClient(build_shared_api(configurations)) as api:
        state = api.get(budget, headers=admin).raise_for_status().json()
        assert state["budget"]["pending_jobs"] == 1 and state["pending_jobs"] == 1


def test_concurrent_request_quota_releases_capacity(tmp_path, monkeypatch):
    path, keys, _ = keyfile(tmp_path, "concurrent")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'concurrent.db'}")
    monkeypatch.setenv("KAVACH_RESOURCE_GOVERNOR", "true")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    entered, release = Event(), Event()
    classify = Inference.classify

    async def hold(inference, text, **kwargs):
        entered.set()
        if not await asyncio.to_thread(release.wait, 5):
            raise RuntimeError("Test request did not release")
        return await classify(inference, text, **kwargs)

    monkeypatch.setattr(Inference, "classify", hold)
    with TestClient(app) as api, ThreadPoolExecutor(max_workers=1) as pool:
        api.put("/v1/resources/budget", headers=keys["administrator"],
                json={"concurrent_requests": 1}).raise_for_status()
        running = pool.submit(api.post, "/v1/moderate", headers=keys["developer"], json={"text": "Garden"})
        try:
            assert entered.wait(5)
            blocked = api.get("/v1/status", headers=keys["developer"])
            assert blocked.status_code == 429 and blocked.json()["quota"] == "request_concurrency"
        finally:
            release.set()
        assert running.result(timeout=5).status_code == 200
        assert api.get("/v1/status", headers=keys["developer"]).status_code == 200


def test_inference_batch_evaluation_and_webhook_budgets(tmp_path, monkeypatch):
    from hashlib import sha256

    from decision_delivery import claim, enqueue, finish
    from storage import webhook_deliveries
    from test_evaluation import fixture

    path, keys, _ = keyfile(tmp_path, "inference-budget")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'inference.db'}")
    monkeypatch.setenv("KAVACH_RESOURCE_GOVERNOR", "true")
    monkeypatch.setenv("KAVACH_INFERENCE_WORKERS", "2")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    entered, release = Event(), Event()
    original = Inference.run

    def hold(inference, text, use_cache):
        entered.set()
        if not release.wait(5):
            raise RuntimeError("Test inference did not release")
        return original(inference, text, use_cache)

    monkeypatch.setattr(Inference, "run", hold)
    with TestClient(app) as api, ThreadPoolExecutor(max_workers=1) as pool:
        url = "/v1/resources/budget"
        admin, developer = keys["administrator"], keys["developer"]
        api.put(url, headers=admin, json={
            "inference_concurrency": 1, "moderation_batch_size": 1,
            "evaluation_samples": 2, "webhook_attempts": 1, "media_job_seconds": 3,
        }).raise_for_status()
        batch = api.post("/v1/moderate/batch", headers=developer, json={"items": [
            {"text": "Garden"}, {"text": "Library"},
        ]})
        assert batch.status_code == 429 and batch.json()["quota"] == "moderation_batch_size"
        evaluation = api.post("/v1/evaluations", headers=keys["ml_engineer"], json=fixture())
        assert evaluation.status_code == 429 and evaluation.json()["quota"] == "evaluation_samples"
        running = pool.submit(api.post, "/v1/moderate", headers=developer, json={"text": "Garden"})
        try:
            assert entered.wait(5)
            blocked = api.post("/v1/moderate", headers=developer, json={"text": "Library"})
            assert blocked.status_code == 429 and blocked.json()["quota"] == "inference_concurrency"
            assert api.get(url, headers=admin).json()["active_inference"] == 1
        finally:
            release.set()
        assert running.result(timeout=5).status_code == 200
        assert api.get(url, headers=admin).json()["active_inference"] == 0

        queue = app.state.queue
        queue.submit("Synthetic encoded media placeholder", "video")
        assert queue.claim("video").process_seconds == 3
        engine, destination = app.state.storage.engine, "https://example.invalid/deliver"
        decision = api.post("/v1/decisions", headers=developer, json={"text": "Gardens are open."}).json()
        with engine.begin() as conn:
            enqueue(conn, destination, decision["id"], decision["review_id"], time())
        lease = claim(engine, sha256(destination.encode()).hexdigest(), governed=True)
        assert lease is not None
        finish(engine, lease, "retry", governed=True)
        with engine.connect() as conn:
            row = conn.execute(webhook_deliveries.select()).one()
        assert row.status == "failed" and row.attempts == 1
