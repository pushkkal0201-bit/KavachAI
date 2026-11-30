"""Optional same-origin browser authentication with opaque server-side sessions."""

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from time import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection, Engine
from starlette.datastructures import Headers

from authorization import AuthPolicy, Principal
from identity import CredentialId, administrator, event, lock, lookup_managed
from reviews import Database
from storage import browser_sessions, managed_credentials

router = APIRouter(prefix="/v1/auth/sessions")
SESSION_COOKIE = "__Host-kavach_session"
CSRF_COOKIE = "__Host-kavach_csrf"
SESSION_PATH = "/v1/auth/sessions"
MAX_SESSIONS_PER_CREDENTIAL = 8


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class SessionRecord(BaseModel):
    id: CredentialId
    tenant: str
    credential_id: CredentialId
    created_at: float
    expires_at: float


@dataclass(frozen=True)
class BrowserSession:
    record: SessionRecord
    principal: Principal
    digest: str
    csrf_digest: str

    def csrf_valid(self, headers: Headers, origin: str) -> bool:
        token = headers.get("x-csrf-token", "")
        return (headers.get("origin") == origin and len(token) == 43
                and compare_digest(self.csrf_digest, digest(token)))


def authenticate_session(engine: Engine, policy: AuthPolicy, token: str) -> BrowserSession | None:
    if len(token) != 43:
        return None
    with engine.connect() as conn:
        row = conn.execute(select(browser_sessions).where(
            browser_sessions.c.digest == digest(token),
            browser_sessions.c.tenant == policy.tenant,
            browser_sessions.c.expires_at > time(),
        )).mappings().first()
        if row is None:
            return None
        principal = lookup_managed(conn, policy, credential_id=row["credential_id"])
        if principal is None:
            return None
        return BrowserSession(SessionRecord.model_validate(row), principal, row["digest"], row["csrf_digest"])


def set_cookies(response: Response, token: str, csrf: str, expires_at: float) -> None:
    max_age = max(0, int(expires_at - time()))
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, secure=True, httponly=True, samesite="strict")
    response.set_cookie(CSRF_COOKIE, csrf, max_age=max_age, secure=True, samesite="strict")


def origin_check(request: Request) -> None:
    origin = request.app.state.settings.browser_session_origin
    if not origin:
        raise HTTPException(404, "Browser authentication is disabled")
    if request.headers.get("origin") != origin:
        raise HTTPException(403, "Browser origin denied")


def selected_session(request: Request) -> BrowserSession:
    session: BrowserSession | None = getattr(request.state, "browser_session", None)
    if session is None:
        raise HTTPException(401, "Browser session required")
    return session


def ensure_current(conn: Connection, policy: AuthPolicy, actor: Principal, credential_id: str) -> float:
    current = lookup_managed(conn, policy, credential_id=credential_id)
    if current is None or current.tenant != actor.tenant or current.principal != actor.principal:
        raise HTTPException(401, "Managed credential unavailable")
    return conn.execute(select(managed_credentials.c.expires_at)
                        .where(managed_credentials.c.id == credential_id)).scalar_one()


@router.post("", status_code=201)
def create_session(request: Request, response: Response, engine: Database) -> SessionRecord:
    origin_check(request)
    actor: Principal | None = getattr(request.state, "principal", None)
    if actor is None or actor._credential_id is None or getattr(request.state, "browser_session", None) is not None:
        raise HTTPException(403, "Managed API credential required")
    credential_id = actor._credential_id
    token, csrf = token_urlsafe(32), token_urlsafe(32)
    with engine.begin() as conn:
        lock(conn)
        now = time()
        issuer_expiry = ensure_current(conn, request.app.state.auth_policy, actor, credential_id)
        conn.execute(delete(browser_sessions).where(browser_sessions.c.expires_at <= now))
        count = conn.scalar(select(func.count()).select_from(browser_sessions)
                            .where(browser_sessions.c.credential_id == credential_id)) or 0
        if count >= MAX_SESSIONS_PER_CREDENTIAL:
            raise HTTPException(429, "Active session capacity reached")
        record = SessionRecord(id=uuid4().hex, tenant=actor.tenant, credential_id=credential_id,
                               created_at=now, expires_at=min(now + request.app.state.settings.browser_session_ttl,
                                                            issuer_expiry))
        conn.execute(browser_sessions.insert().values(**record.model_dump(), digest=digest(token),
                                                      csrf_digest=digest(csrf)))
        event(conn, actor, "session_created", record.id, credential_id=credential_id)
    set_cookies(response, token, csrf, record.expires_at)
    return record


@router.get("/current")
def current_session(request: Request) -> SessionRecord:
    return selected_session(request).record


@router.post("/current/rotate")
def rotate_session(request: Request, response: Response, engine: Database) -> SessionRecord:
    session = selected_session(request)
    record, actor = session.record, session.principal
    token, csrf = token_urlsafe(32), token_urlsafe(32)
    with engine.begin() as conn:
        lock(conn)
        ensure_current(conn, request.app.state.auth_policy, actor, record.credential_id)
        rotated = conn.execute(update(browser_sessions).where(
            browser_sessions.c.id == record.id, browser_sessions.c.digest == session.digest,
            browser_sessions.c.tenant == actor.tenant, browser_sessions.c.expires_at > time(),
        ).values(digest=digest(token), csrf_digest=digest(csrf)))
        if rotated.rowcount != 1:
            raise HTTPException(401, "Browser session unavailable")
        event(conn, actor, "session_rotated", record.id, credential_id=record.credential_id)
    set_cookies(response, token, csrf, record.expires_at)
    return record


@router.delete("/current", status_code=204)
def logout(request: Request, response: Response, engine: Database) -> None:
    session = selected_session(request)
    actor, record = session.principal, session.record
    with engine.begin() as conn:
        lock(conn)
        removed = conn.execute(delete(browser_sessions).where(
            browser_sessions.c.id == record.id, browser_sessions.c.tenant == actor.tenant,
            browser_sessions.c.digest == session.digest,
        ))
        if removed.rowcount:
            event(conn, actor, "session_terminated", record.id, credential_id=record.credential_id)
    response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, secure=True, samesite="strict")


@router.get("")
def inventory(request: Request, engine: Database) -> list[SessionRecord]:
    actor = administrator(request)
    with engine.connect() as conn:
        rows = conn.execute(select(browser_sessions).join(
            managed_credentials, browser_sessions.c.credential_id == managed_credentials.c.id,
        ).where(browser_sessions.c.tenant == actor.tenant, browser_sessions.c.expires_at > time(),
                managed_credentials.c.revoked_at.is_(None), managed_credentials.c.expires_at > time())
            .order_by(browser_sessions.c.created_at.desc(), browser_sessions.c.id).limit(100)).mappings()
        return [SessionRecord.model_validate(row) for row in rows]


@router.delete("/{ident}", status_code=204)
def revoke_session(ident: CredentialId, request: Request, engine: Database) -> None:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        removed = conn.execute(delete(browser_sessions).where(
            browser_sessions.c.id == ident, browser_sessions.c.tenant == actor.tenant,
        ))
        if removed.rowcount:
            event(conn, actor, "session_revoked", ident)
