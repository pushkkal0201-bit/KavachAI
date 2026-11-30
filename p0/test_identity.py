import os

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from config import Settings
from main import app
from shared_tenants import build_shared_api
from test_authorization import keyfile


def test_managed_credentials_persist_rotate_and_fail_closed(tmp_path, monkeypatch):
    path, keys, _ = keyfile(tmp_path, "identity-fixture")
    database = os.getenv("KAVACH_IDENTITY_TEST_DATABASE", f"sqlite:///{tmp_path / 'identity.db'}")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", database)
    monkeypatch.setenv("KAVACH_MANAGED_IDENTITY", "true")
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0018_review_provenance")
    command.upgrade(cfg, "head")
    admin = keys["administrator"]
    root = "/v1/identity"
    payload = {"name": "Local automation", "lifetime_seconds": 3600}
    user_path = f"{root}/users/automation"
    with TestClient(app) as api:
        assert api.get(f"{root}/users", headers=keys["developer"]).status_code == 403
        assert api.post(f"{root}/users", headers=admin, json={
            "principal": "automation", "role": "administrator",
        }).status_code == 422
        api.post(f"{root}/users", headers=admin, json={
            "principal": "automation", "role": "developer",
        }).raise_for_status()
        issued = api.post(f"{user_path}/credentials", headers=admin, json=payload).raise_for_status().json()
        old = {"X-API-Key": issued["token"]}
        assert api.get("/v1/auth/whoami", headers=old).json()["principal"] == "automation"
        assert issued["token"] not in api.get(f"{user_path}/credentials", headers=admin).text
        assert api.get(f"{root}/users", headers=old).status_code == 403
    target = app if os.getenv("KAVACH_IDENTITY_TEST_DATABASE") else build_shared_api([
        Settings(database_url=database, role_keyfile=str(path), managed_identity=True, job_worker=False),
    ])
    with TestClient(target) as api:
        assert api.get("/v1/auth/whoami", headers=old).status_code == 200
        replacement = api.post(f"{root}/credentials/{issued['id']}/rotate", headers=admin,
                               json=payload).raise_for_status().json()
        new = {"X-API-Key": replacement["token"]}
        assert api.get("/v1/auth/whoami", headers=old).status_code == 401
        assert api.get("/v1/auth/whoami", headers=new).status_code == 200
        api.put(f"{user_path}/status", headers=admin, json={"active": False}).raise_for_status()
        api.put(f"{user_path}/status", headers=admin, json={"active": True}).raise_for_status()
        assert api.get("/v1/auth/whoami", headers=new).status_code == 401
        assert api.get("/v1/auth/whoami", headers=admin).status_code == 200
        events = api.get(f"{root}/events", headers=admin).raise_for_status().json()
        assert any(event["action"] == "credential_rotated" for event in events)
        assert replacement["token"] not in str(events)
        scoped = api.post(f"{user_path}/credentials", headers=admin, json={
            **payload, "scopes": ["decisions:read"],
        }).raise_for_status().json()
        limited = {"X-API-Key": scoped["token"]}
        assert api.get("/v1/auth/whoami", headers=limited).status_code == 200
        assert api.get("/v1/decisions", headers=limited).status_code == 200
        assert api.post("/v1/decisions", headers=limited, json={"text": "Garden open."}).status_code == 403
        assert api.post("/v1/moderate", headers=limited, json={"text": "Garden open."}).status_code == 403
        assert api.post(f"{root}/credentials/{scoped['id']}/rotate", headers=admin,
                        json={**payload, "scopes": ["decisions:read", "decisions:write"]}).status_code == 409
        assert api.get("/v1/decisions", headers=limited).status_code == 200
        narrowed = api.post(f"{root}/credentials/{scoped['id']}/rotate", headers=admin,
                            json=payload).raise_for_status().json()
        assert narrowed["scopes"] == ["decisions:read"]
        assert api.get("/v1/auth/whoami", headers=limited).status_code == 401
        current = {"X-API-Key": narrowed["token"]}
        assert api.get("/v1/decisions", headers=current).status_code == 200
        assert api.get("/v1/identity/users", headers=current).status_code == 403
        assert api.post(f"{user_path}/credentials", headers=admin,
                        json={**payload, "scopes": ["not-a-scope"]}).status_code == 422
        auditor_scope = api.post(f"{user_path}/credentials", headers=admin,
                                 json={**payload, "scopes": ["audit-timeline:read"]}).raise_for_status().json()
        assert api.get("/v1/audit-timeline", headers={"X-API-Key": auditor_scope["token"]}).status_code == 403
        timeline = api.get("/v1/audit-timeline?kind=identity", headers=admin).raise_for_status().json()
        assert any(row["action"] == "credential_created" for row in timeline["items"])
        assert all(row["integrity"] == "unsigned" for row in timeline["items"])
        assert narrowed["token"] not in str(timeline)

    command.downgrade(cfg, "0019_managed_identity")
    command.upgrade(cfg, "head")
    with TestClient(target) as api:
        assert api.get("/v1/auth/whoami", headers=current).status_code == 401
        assert api.get("/v1/auth/whoami", headers=admin).status_code == 200
