import os
from time import time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from browser_sessions import CSRF_COOKIE, SESSION_COOKIE
from config import Settings
from main import app
from shared_tenants import build_shared_api
from test_authorization import keyfile

ORIGIN = "https://testserver"
SESSIONS = "/v1/auth/sessions"


def provision(api, admin):
    api.post("/v1/identity/users", headers=admin, json={
        "principal": "browser-fixture", "role": "developer",
    }).raise_for_status()
    return api.post("/v1/identity/users/browser-fixture/credentials", headers=admin, json={
        "name": "Browser fixture", "lifetime_seconds": 600, "scopes": ["moderation:execute"],
    }).raise_for_status().json()


def test_session_origin_csrf_rotation_and_lifecycle(tmp_path, monkeypatch):
    path, keys, _ = keyfile(tmp_path, "browser-a")
    database = os.getenv("KAVACH_BROWSER_SESSION_TEST_DATABASE", f"sqlite:///{tmp_path / 'browser.db'}")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", database)
    monkeypatch.setenv("KAVACH_MANAGED_IDENTITY", "true")
    monkeypatch.setenv("KAVACH_BROWSER_SESSION_ORIGIN", ORIGIN)
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    admin = keys["administrator"]
    with TestClient(app, base_url=ORIGIN) as api:
        issued = provision(api, admin)
        api_key = {"X-API-Key": issued["token"]}
        assert api.post(SESSIONS, headers=api_key).status_code == 403
        assert api.post(SESSIONS, headers={**admin, "Origin": ORIGIN}).status_code == 403
        response = api.post(SESSIONS, headers={**api_key, "Origin": ORIGIN}).raise_for_status()
        record = response.json()
        cookies = response.headers.get_list("set-cookie")
        session_cookie = next(value for value in cookies if value.startswith(SESSION_COOKIE))
        assert all(attribute in session_cookie.lower() for attribute in ("httponly", "secure", "samesite=strict", "path=/"))
        assert api.cookies[SESSION_COOKIE] not in response.text
        assert record["expires_at"] <= issued["expires_at"]
        assert api.get(SESSIONS, headers=admin).json()[0]["id"] == record["id"]
        assert api.get(SESSIONS).status_code == 403
        assert api.get("/v1/auth/whoami").json()["principal"] == "browser-fixture"
        body = {"text": "Garden"}
        assert api.post("/v1/moderate", json=body).status_code == 403
        csrf = {"Origin": ORIGIN, "X-CSRF-Token": api.cookies[CSRF_COOKIE]}
        assert api.post("/v1/moderate", json=body, headers={**csrf, "Origin": "https://other.test"}).status_code == 403
        assert api.post("/v1/moderate", json=body, headers=csrf).status_code == 200
        assert api.post("/v1/jobs", json=body, headers=csrf).status_code == 403
        old = api.cookies[SESSION_COOKIE]
        assert api.post(f"{SESSIONS}/current/rotate", headers=csrf).json() == record
        tokens = {name: api.cookies[name] for name in (SESSION_COOKIE, CSRF_COOKIE)}
        assert tokens[SESSION_COOKIE] != old and tokens[CSRF_COOKIE] != csrf["X-CSRF-Token"]
        assert api.post("/v1/moderate", json=body, headers=csrf).status_code == 403
        assert api.get("/v1/auth/whoami", headers={"X-API-Key": "invalid"}).status_code == 401

    with TestClient(app, base_url=ORIGIN) as api:
        assert api.get(f"{SESSIONS}/current", headers={"Cookie": f"{SESSION_COOKIE}={old}"}).status_code == 401
        cookie_header = {"Cookie": f"{SESSION_COOKIE}={tokens[SESSION_COOKIE]}"}
        assert api.get(f"{SESSIONS}/current", headers=cookie_header).json() == record
        csrf = {**cookie_header, "Origin": ORIGIN, "X-CSRF-Token": tokens[CSRF_COOKIE]}
        assert api.delete(f"{SESSIONS}/current", headers=cookie_header).status_code == 403
        assert api.delete(f"{SESSIONS}/current", headers=csrf).status_code == 204
        assert api.get(f"{SESSIONS}/current", headers=cookie_header).status_code == 401
        api.post(SESSIONS, headers={**api_key, "Origin": ORIGIN}).raise_for_status()
        current = api.get(f"{SESSIONS}/current").json()
        api.delete(f"{SESSIONS}/{current['id']}", headers=admin).raise_for_status()
        assert api.get(f"{SESSIONS}/current").status_code == 401

        api.post(SESSIONS, headers={**api_key, "Origin": ORIGIN}).raise_for_status()
        now = time()
        with monkeypatch.context() as clock:
            clock.setattr("browser_sessions.time", lambda: now + 900)
            assert api.get(f"{SESSIONS}/current").status_code == 401
        api.post("/v1/identity/users/browser-fixture/role-changes", headers=admin, json={
            "role": "auditor", "reason": "least_privilege",
        }).raise_for_status()
        assert api.get(f"{SESSIONS}/current").status_code == 401
        assert api.get("/v1/auth/whoami", headers=api_key).status_code == 401


def test_shared_session_binding_and_user_deactivation(tmp_path, monkeypatch):
    configs, administrators = [], []
    for tenant in ("one", "two"):
        path, keys, _ = keyfile(tmp_path, tenant)
        database = f"sqlite:///{tmp_path / (tenant + '.db')}"
        monkeypatch.setenv("KAVACH_DATABASE_URL", database)
        monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
        command.upgrade(Config("alembic.ini"), "head")
        with TestClient(app):
            pass
        configs.append(Settings(database_url=database, role_keyfile=str(path), managed_identity=True,
                                job_worker=False, browser_session_origin=ORIGIN))
        administrators.append(keys["administrator"])

    with TestClient(build_shared_api(configs), base_url=ORIGIN) as api:
        issued = provision(api, administrators[0])
        record = api.post(SESSIONS, headers={
            "X-API-Key": issued["token"], "Origin": ORIGIN,
        }).raise_for_status().json()
        assert api.get(f"{SESSIONS}/current").json()["tenant"] == "one"
        assert api.get(SESSIONS, headers=administrators[1]).json() == []
        api.delete(f"{SESSIONS}/{record['id']}", headers=administrators[1]).raise_for_status()
        assert api.get(f"{SESSIONS}/current").status_code == 200
        token = api.cookies[SESSION_COOKIE]
        api.put("/v1/identity/users/browser-fixture/status", headers=administrators[0], json={
            "active": False,
        }).raise_for_status()
        assert api.get(f"{SESSIONS}/current").status_code == 401

    with TestClient(build_shared_api([configs[1]]), base_url=ORIGIN) as api:
        assert api.get(f"{SESSIONS}/current", headers={"Cookie": f"{SESSION_COOKIE}={token}"}).status_code == 401
