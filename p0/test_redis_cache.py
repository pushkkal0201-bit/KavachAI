"""Run against a real disposable Redis instance using KAVACH_TEST_REDIS_URL."""

import os
import time
from uuid import uuid4

import pytest
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from cache import ModerationCache
from core import TextClassifier


@pytest.fixture
def redis_client():
    url = os.getenv("KAVACH_TEST_REDIS_URL")
    if not url:
        pytest.skip("KAVACH_TEST_REDIS_URL is required for live Redis tests")
    client = Redis.from_url(url, socket_timeout=0.25, socket_connect_timeout=0.25, retry=Retry(NoBackoff(), 0))
    try:
        assert client.ping()
        yield client
    finally:
        client.close()


def test_live_cache_expiry_version_privacy_and_recovery(redis_client):
    calls = []

    def model(content):
        calls.append(content)
        return [{"label": "risk", "score": 0.1}]

    classifier = TextClassifier(model)
    secret = uuid4().hex
    cache = ModerationCache(redis_client, "model-a", secret, 1)
    upgraded = ModerationCache(redis_client, "model-b", secret, 1)
    content = "Synthetic moderation fixture"
    key = cache.key(content, classifier)
    assert upgraded.key(content, classifier) != key
    cache.classify(content, classifier)
    assert cache.classify(content, classifier)["scores"] == {"risk": 0.1}
    assert len(calls) == 1
    assert content.encode() not in redis_client.get(key)
    privacy = "fixture@example.test"
    cache.classify(privacy, classifier)
    assert not redis_client.exists(cache.key(privacy, classifier))

    redis_client.set(
        key, '{"decision":"ALLOW","signals":[],"scores":{},"matched_labels":[],"reason":"fixture"}', ex=1,
    )
    assert cache.classify(content, classifier)["scores"] == {"risk": 0.1}
    assert redis_client.pttl(key) > 0
    # A short Redis-side pause forces an actual socket timeout and later recovery.
    redis_client.client_pause(650)
    assert cache.classify(content, classifier)["scores"] == {"risk": 0.1}
    assert len(calls) == 4
    time.sleep(0.75)
    assert redis_client.ping()
    redis_client.delete(key)
    cache.classify(content, classifier)
    deadline = time.monotonic() + 3
    while redis_client.exists(key) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not redis_client.exists(key)


def test_api_uses_live_opt_in_cache(redis_client, monkeypatch):
    from fastapi.testclient import TestClient

    import main

    calls = []

    def classify(content):
        calls.append(content)
        return [{"label": "risk", "score": 0.25}]

    text = "Benign live API fixture " + uuid4().hex
    monkeypatch.setenv("KAVACH_REDIS_URL", os.environ["KAVACH_TEST_REDIS_URL"])
    monkeypatch.setenv("KAVACH_CACHE_SECRET", uuid4().hex)
    monkeypatch.setenv("KAVACH_MODEL_VERSION", "synthetic-api-fixture")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(classify))
    with TestClient(main.app) as api:
        assert api.post("/v1/moderate", json={"text": text}).json()["scores"] == {"risk": 0.25}
        assert api.post("/v1/classify", json={"text": text}).json()["scores"] == {"risk": 0.25}
        assert len(calls) == 1
        assert 'kavach_cache_events_total{outcome="hit"}' in api.get("/metrics/").text
