import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from config import Settings
from main import app
from shared_tenants import build_shared_api
from test_authorization import keyfile


@pytest.mark.parametrize("backend", ["sqlite", "postgresql"])
def test_shared_process_routes_by_credential_and_preserves_separate_data(tmp_path, monkeypatch, backend):
    configs = []
    tokens = []
    for name in ("orchard", "library"):
        file, keys, _ = keyfile(tmp_path, name)
        database = f"sqlite:///{(tmp_path / (name + '.db')).as_posix()}"
        if backend == "postgresql":
            database = os.getenv(f"KAVACH_TEST_PG_{name.upper()}")
            if not database:
                pytest.skip("Separate PostgreSQL fixtures are unavailable")
        monkeypatch.setenv("KAVACH_DATABASE_URL", database)
        monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(file))
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app):
            pass
        configs.append(Settings(database_url=database, role_keyfile=str(file), job_worker=False))
        tokens.append(keys)
    if backend == "postgresql":
        from sqlalchemy import create_engine
        from sqlalchemy.engine import make_url
        from sqlalchemy.exc import OperationalError

        orchard, library = [make_url(item.database_url.get_secret_value()) for item in configs]
        wrong = create_engine(orchard.set(database=library.database), hide_parameters=True)
        try:
            with pytest.raises(OperationalError), wrong.connect():
                pass
        finally:
            wrong.dispose()
    if backend == "sqlite":
        with pytest.raises(ValueError, match="distinct"):
            build_shared_api([configs[0], configs[0]])
    with TestClient(build_shared_api(configs)) as api:
        assert api.get("/v1/activity").status_code == 401
        record = api.post("/v1/decisions", headers=tokens[0]["developer"],
                          json={"text": "A quiet orchard."}).raise_for_status().json()
        decision = f"/v1/decisions/{record['id']}"
        left, right = (keys["reviewer"] for keys in tokens)
        assert api.get(f"{decision}/graph", headers=left).status_code == 200
        assert api.get(f"{decision}/graph", headers=right).status_code == 404
        assert api.post(f"{decision}/replay", headers=right).status_code == 404
        assert api.get("/v1/activity", headers=right).json()["items"] == []
        assert api.get(f"/v1/reviews/{record['review_id']}", headers=right).status_code == 404
        assert api.get("/v1/auth/whoami", headers=right).json()["tenant"] == "library"
        assert api.get("/metrics", headers=right).status_code == 404
        job = api.post("/v1/jobs", headers=tokens[0]["developer"],
                       json={"text": "The trees bloom in spring."}).raise_for_status().json()
        assert api.get(f"/v1/jobs/{job['id']}", headers=tokens[1]["developer"]).status_code == 404
        with ThreadPoolExecutor(max_workers=2) as pool:
            feeds = list(pool.map(lambda key: api.get("/v1/activity", headers=key).raise_for_status().json(),
                                  [left, right]))
        assert [len(feed["items"]) for feed in feeds] == [1, 0]

    first_file, second_file = [Path(config.role_keyfile) for config in configs]
    first_policy, second_policy = [json.loads(path.read_text()) for path in (first_file, second_file)]
    second_policy["credentials"][0]["sha256"] = first_policy["credentials"][0]["sha256"]
    second_file.write_text(json.dumps(second_policy), encoding="utf-8")
    with pytest.raises(RuntimeError, match="credential digests"), TestClient(build_shared_api(configs)):
        pass


def test_shared_redis_requires_distinct_authenticated_instances(tmp_path, monkeypatch):
    redis_a, redis_b = os.getenv("KAVACH_TEST_REDIS_A"), os.getenv("KAVACH_TEST_REDIS_B")
    if not redis_a or not redis_b:
        pytest.skip("Two isolated Redis fixtures are unavailable")
    from redis import Redis

    configs = []
    for name, url in (("orchard", redis_a), ("library", redis_b)):
        file, _, _ = keyfile(tmp_path, name)
        database = f"sqlite:///{(tmp_path / (name + '.db')).as_posix()}"
        monkeypatch.setenv("KAVACH_DATABASE_URL", database)
        monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(file))
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app):
            pass
        configs.append(Settings(
            database_url=database, role_keyfile=str(file), job_worker=False,
            redis_url=url, cache_secret="synthetic-test-cache-key", model_version="fixture",
        ))
    with Redis.from_url(redis_a) as first, Redis.from_url(redis_b) as second:
        with TestClient(build_shared_api(configs)):
            first.set("isolation-fixture", "orchard", ex=30)
            assert second.get("isolation-fixture") is None
    same = configs[1].model_copy(update={"redis_url": configs[0].redis_url})
    with pytest.raises(RuntimeError, match="distinct Redis"), TestClient(build_shared_api([configs[0], same])):
        pass


def test_shared_startup_never_claims_unbound_database(tmp_path, monkeypatch):
    from pydantic import SecretStr
    from sqlalchemy import create_engine, select

    from authorization import TENANT
    from storage import service_metadata

    key_path, _, _ = keyfile(tmp_path, "unbound")
    database = f"sqlite:///{(tmp_path / 'unbound.db').as_posix()}"
    monkeypatch.setenv("KAVACH_DATABASE_URL", database)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(database_url=database, role_keyfile=str(key_path), job_worker=False)

    with pytest.raises(RuntimeError, match="existing owner binding"), TestClient(build_shared_api([settings])):
        pass

    engine = create_engine(database)
    try:
        with engine.connect() as conn:
            assert conn.scalar(select(service_metadata.c.value).where(service_metadata.c.key == TENANT)) is None
    finally:
        engine.dispose()

    encoded_default = settings.model_copy(update={
        "redis_url": SecretStr("redis://%64efault:fixture@127.0.0.1:6379/0"),
        "cache_secret": SecretStr("synthetic-test-cache-secret"),
        "model_version": "fixture",
    })
    with pytest.raises(ValueError, match="named ACL"):
        build_shared_api([encoded_default])
