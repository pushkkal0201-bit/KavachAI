"""Optional managed service credentials within an operator-bound tenant."""

from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.engine import Connection, Engine

from authorization import AuthPolicy, Identifier, Principal
from reviews import Database
from storage import identity_events, managed_credentials, managed_identities, service_metadata

router = APIRouter(prefix="/v1/identity")
ManagedRole = Literal["ml_engineer", "reviewer", "developer", "policy_manager", "auditor"]
TOKEN_PREFIX = "kavach_managed_"
CredentialId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
RESOURCES = frozenset({
    "moderate", "classify", "jobs", "media", "privacy", "guardrails",
    "decisions", "reviews", "policies", "risk", "models", "model-lifecycle",
    "deployments", "evaluations", "drift", "operations", "activity",
    "audit-timeline", "integrations",
})
VALID_SCOPES = frozenset(f"{resource}:{action}" for resource in RESOURCES for action in ("read", "write"))


@dataclass(frozen=True)
class AuthenticatedIdentity:
    # Keep scopes out of Principal: historical signed actor records are unchanged.
    principal: Principal
    scopes: frozenset[str] | None = None

    def allows(self, method: str, path: str) -> bool:
        if self.scopes is None:
            return True
        if method == "GET" and path in {"/v1/auth/whoami", "/v1/status"}:
            return True
        parts = path.strip("/").split("/")
        if len(parts) < 2 or parts[0] != "v1":
            return False
        action = "read" if method == "GET" else "write"
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            return False
        return f"{parts[1]}:{action}" in self.scopes


class User(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal: Identifier
    role: ManagedRole


class UserRecord(User):
    active: bool


class UserStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


class CredentialRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    lifetime_seconds: int = Field(ge=60, le=90 * 86400)
    scopes: list[str] | None = Field(default=None, max_length=40)

    @field_validator("scopes")
    @classmethod
    def valid_scopes(cls, scopes: list[str] | None) -> list[str] | None:
        if scopes is not None and (len(set(scopes)) != len(scopes) or not set(scopes) <= VALID_SCOPES):
            raise ValueError("Unknown or duplicate credential scope")
        return sorted(scopes) if scopes is not None else None


class CredentialRecord(BaseModel):
    id: CredentialId
    principal: Identifier
    name: str
    expires_at: float
    revoked_at: float | None = None
    scopes: list[str] | None = None


class IssuedCredential(CredentialRecord):
    token: str


def authenticate_managed(engine: Engine, policy: AuthPolicy, token: str) -> AuthenticatedIdentity | None:
    credentials, users = managed_credentials.c, managed_identities.c
    with engine.connect() as conn:
        row = conn.execute(select(users.principal, users.role, credentials.scopes)
                           .join(managed_credentials, credentials.principal == users.principal)
                           .where(credentials.digest == sha256(token.encode()).hexdigest(),
                                  credentials.revoked_at.is_(None), credentials.expires_at > time(),
                                  users.active == 1)).first()
    if row is None or row.role == "administrator" or any(entry.principal == row.principal for entry in policy.credentials):
        return None
    scopes = row.scopes
    if scopes is not None and (not isinstance(scopes, list) or any(not isinstance(s, str) or s not in VALID_SCOPES for s in scopes)):
        return None
    return AuthenticatedIdentity(Principal(tenant=policy.tenant, principal=row.principal, role=row.role),
                                 frozenset(scopes) if scopes is not None else None)


def administrator(request: Request) -> Principal:
    principal: Principal | None = getattr(request.state, "principal", None)
    if not request.app.state.settings.managed_identity or principal is None or principal.role != "administrator":
        raise HTTPException(403, "Managed identity requires a named administrator")
    return principal


def lock(conn: Connection) -> None:
    conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))


def event(conn: Connection, actor: Principal, action: str, target: str) -> None:
    ident, now = uuid4().hex, time()
    conn.execute(identity_events.insert().values(id=ident, occurred_at=now, event={
        "id": ident, "occurred_at": now, "actor": actor.model_dump(), "action": action,
        "target": target, "result": "success",
    }))


def user_row(conn: Connection, principal: str) -> UserRecord:
    row = conn.execute(select(managed_identities).where(managed_identities.c.principal == principal)).mappings().first()
    if row is None:
        raise HTTPException(404, "Managed user not found")
    return UserRecord.model_validate(row)


@router.get("/users")
def users(request: Request, engine: Database, after: Identifier | None = None,
          limit: Annotated[int, Query(ge=1, le=100)] = 25) -> list[UserRecord]:
    administrator(request)
    query = select(managed_identities).order_by(managed_identities.c.principal).limit(limit)
    if after is not None:
        query = query.where(managed_identities.c.principal > after)
    with engine.connect() as conn:
        return [UserRecord.model_validate(row) for row in conn.execute(query).mappings()]


@router.post("/users", status_code=201)
def create_user(body: User, request: Request, engine: Database) -> UserRecord:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        existing = conn.scalar(select(managed_identities.c.principal)
                               .where(managed_identities.c.principal == body.principal))
        if existing or any(entry.principal == body.principal for entry in request.app.state.auth_policy.credentials):
            raise HTTPException(409, "Identity already exists")
        conn.execute(managed_identities.insert().values(**body.model_dump(), active=1))
        event(conn, actor, "user_created", body.principal)
        return user_row(conn, body.principal)


@router.put("/users/{principal}/status")
def set_status(principal: Identifier, body: UserStatus, request: Request, engine: Database) -> UserRecord:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        record = user_row(conn, principal)
        if record.active != body.active:
            conn.execute(update(managed_identities).where(managed_identities.c.principal == principal)
                         .values(active=int(body.active)))
            if not body.active:
                conn.execute(update(managed_credentials).where(managed_credentials.c.principal == principal,
                                                               managed_credentials.c.revoked_at.is_(None))
                             .values(revoked_at=time()))
            event(conn, actor, "user_activated" if body.active else "user_deactivated", principal)
        return user_row(conn, principal)


@router.get("/users/{principal}/credentials")
def credentials(principal: Identifier, request: Request, engine: Database) -> list[CredentialRecord]:
    administrator(request)
    with engine.connect() as conn:
        user_row(conn, principal)
        rows = conn.execute(select(managed_credentials).where(managed_credentials.c.principal == principal)
                            .order_by(managed_credentials.c.expires_at.desc()).limit(100)).mappings()
        return [CredentialRecord.model_validate(row) for row in rows]


def issue(conn: Connection, principal: str, body: CredentialRequest) -> IssuedCredential:
    if not user_row(conn, principal).active:
        raise HTTPException(409, "Managed user is inactive")
    token = TOKEN_PREFIX + token_urlsafe(32)
    record = CredentialRecord(id=uuid4().hex, principal=principal, name=body.name,
                              expires_at=time() + body.lifetime_seconds, scopes=body.scopes)
    conn.execute(managed_credentials.insert().values(**record.model_dump(), digest=sha256(token.encode()).hexdigest()))
    return IssuedCredential(**record.model_dump(), token=token)


@router.post("/users/{principal}/credentials", status_code=201)
def create_credential(principal: Identifier, body: CredentialRequest,
                      request: Request, engine: Database) -> IssuedCredential:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        record = issue(conn, principal, body)
        event(conn, actor, "credential_created", record.id)
        return record


def revoke(conn: Connection, ident: str, *, rotating: bool = False) -> str | None:
    query = select(managed_credentials).where(managed_credentials.c.id == ident)
    row = conn.execute(query).mappings().first()
    if row is None:
        raise HTTPException(404, "Credential not found")
    if row["revoked_at"] is not None:
        if rotating:
            raise HTTPException(409, "Credential already revoked")
        return None
    conn.execute(update(managed_credentials).where(managed_credentials.c.id == ident).values(revoked_at=time()))
    return row["principal"]


@router.post("/credentials/{ident}/rotate", status_code=201)
def rotate_credential(ident: CredentialId, body: CredentialRequest,
                      request: Request, engine: Database) -> IssuedCredential:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        previous = conn.execute(select(managed_credentials.c.scopes).where(managed_credentials.c.id == ident)).first()
        if previous is None:
            raise HTTPException(404, "Credential not found")
        if previous.scopes is not None:
            if body.scopes is None:
                body = body.model_copy(update={"scopes": previous.scopes})
            elif not set(body.scopes) <= set(previous.scopes):
                raise HTTPException(409, "Rotation cannot expand credential scopes")
        principal = revoke(conn, ident, rotating=True)
        assert principal is not None
        record = issue(conn, principal, body)
        event(conn, actor, "credential_rotated", ident)
        event(conn, actor, "credential_created", record.id)
        return record


@router.delete("/credentials/{ident}", status_code=204)
def revoke_credential(ident: CredentialId, request: Request, engine: Database) -> None:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        if revoke(conn, ident):
            event(conn, actor, "credential_revoked", ident)


@router.get("/events")
def history(request: Request, engine: Database) -> list[dict]:
    administrator(request)
    with engine.connect() as conn:
        return list(conn.scalars(select(identity_events.c.event)
                                 .order_by(identity_events.c.occurred_at.desc(), identity_events.c.id).limit(100)))
