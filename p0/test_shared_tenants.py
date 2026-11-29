import json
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


def test_shared_process_routes_by_credential_and_preserves_separate_data(tmp_path, monkeypatch):
    configs = []
    tokens = []
    for name in ("orchard", "library"):
        file, keys, _ = keyfile(tmp_path, name)
        database = f"sqlite:///{(tmp_path / (name + '.db')).as_posix()}"
        monkeypatch.setenv("KAVACH_DATABASE_URL", database)
        monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(file))
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app):
            pass
        configs.append(Settings(database_url=database, role_keyfile=str(file), job_worker=False))
        tokens.append(keys)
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
