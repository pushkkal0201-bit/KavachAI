"""Optional managed service credentials within an operator-bound tenant."""

from hashlib import sha256
from json import dumps
from secrets import token_urlsafe
from time import time
from typing import Annotated, Literal, get_args
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection, Engine

from authorization import AuthPolicy, Identifier, Principal
from credential_scopes import LEGACY_SCOPE_NAMES, ROLE_SCOPES, Scope
from reviews import Database
from storage import (
    browser_sessions, identity_events, identity_role_changes, managed_credentials, managed_identities, service_metadata,
)

router = APIRouter(prefix="/v1/identity")
ManagedRole = Literal["ml_engineer", "reviewer", "developer", "policy_manager", "auditor"]
TOKEN_PREFIX = "kavach_managed_"
ScopeList = TypeAdapter(tuple[str, ...])
SCOPE_NAMES = frozenset(get_args(Scope))
CredentialId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class User(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal: Identifier
    role: ManagedRole


class UserRecord(User):
    active: bool
    role_revision: int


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
        if scopes is None:
            return None
        unique = set(scopes)
        if len(unique) != len(scopes) or not (unique <= SCOPE_NAMES or unique <= LEGACY_SCOPE_NAMES):
            raise ValueError("Unknown, duplicate or mixed-format credential scopes")
        return sorted(scopes)


class CredentialRecord(BaseModel):
    id: CredentialId
    principal: Identifier
    name: str
    expires_at: float
    revoked_at: float | None = None
    scopes: tuple[str, ...] | None = None


class IssuedCredential(CredentialRecord):
    token: str


def authenticate_managed(engine: Engine, policy: AuthPolicy, token: str) -> Principal | None:
    with engine.connect() as conn:
        return lookup_managed(conn, policy, digest=sha256(token.encode()).hexdigest())


def lookup_managed(conn: Connection, policy: AuthPolicy, *, digest: str | None = None,
                   credential_id: str | None = None) -> Principal | None:
    credentials, users = managed_credentials.c, managed_identities.c
    match = credentials.digest == digest if digest is not None else credentials.id == credential_id
    row = conn.execute(select(users.principal, users.role, credentials.id, credentials.scopes, credentials.scope_version)
                       .join(managed_credentials, credentials.principal == users.principal)
                       .where(match, credentials.revoked_at.is_(None), credentials.expires_at > time(),
                              users.active == 1)).first()
    if row is None or row.role == "administrator" or any(entry.principal == row.principal for entry in policy.credentials):
        return None
    ceiling = ROLE_SCOPES.get(row.role, frozenset())
    try:
        principal = Principal(tenant=policy.tenant, principal=row.principal, role=row.role)
        stored = ScopeList.validate_python(row.scopes)
        if row.scope_version == 1 and set(stored) <= LEGACY_SCOPE_NAMES:
            scopes = stored
        elif row.scope_version == 2 and set(stored) <= SCOPE_NAMES:
            scopes = tuple(scope for scope in ceiling if scope in stored)
        else:
            return None
    except ValidationError:
        return None
    principal._credential_id = row.id
    principal._scopes = tuple(sorted(scopes))
    principal._legacy_scopes = row.scope_version == 1
    return principal


def administrator(request: Request) -> Principal:
    principal: Principal | None = getattr(request.state, "principal", None)
    if (not request.app.state.settings.managed_identity or principal is None
            or principal.role != "administrator" or principal._credential_id is not None):
        raise HTTPException(403, "Managed identity requires a named administrator")
    return principal


def lock(conn: Connection) -> None:
    conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))


def event(conn: Connection, actor: Principal, action: str, target: str, **details: object) -> None:
    ident, now = uuid4().hex, time()
    conn.execute(identity_events.insert().values(id=ident, occurred_at=now, event={
        "id": ident, "occurred_at": now, "actor": actor.model_dump(), "action": action,
        "target": target, "result": "success", **details,
    }))


def user_row(conn: Connection, principal: str) -> UserRecord:
    row = conn.execute(select(managed_identities).where(managed_identities.c.principal == principal)).mappings().first()
    if row is None:
        raise HTTPException(404, "Managed user not found")
    return UserRecord.model_validate(row)


@router.get("/users")
def users(request: Request, engine: Database, after: Identifier | None = None,
          limit: Annotated[int, Query(ge=1, le=100)] = 25, search: Identifier | None = None,
          role: ManagedRole | None = None, active: bool | None = None) -> list[UserRecord]:
    administrator(request)
    query = select(managed_identities).order_by(managed_identities.c.principal).limit(limit)
    if after is not None:
        query = query.where(managed_identities.c.principal > after)
    if search is not None:
        query = query.where(managed_identities.c.principal.icontains(search, autoescape=True))
    if role is not None:
        query = query.where(managed_identities.c.role == role)
    if active is not None:
        query = query.where(managed_identities.c.active == int(active))
    with engine.connect() as conn:
        return [UserRecord.model_validate(row) for row in conn.execute(query).mappings()]


@router.get("/users/{principal}")
def inspect_user(principal: Identifier, request: Request, engine: Database) -> UserRecord:
    administrator(request)
    with engine.connect() as conn:
        return user_row(conn, principal)


@router.get("/metadata")
def identity_metadata(request: Request) -> dict:
    administrator(request)
    return {"roles": {role: sorted(scopes) for role, scopes in ROLE_SCOPES.items()}}


class TenantOverview(BaseModel):
    tenant: Identifier
    database: str
    redis: str
    job_worker: bool
    resource_governor: bool
    browser_sessions: bool
    role_approval_required: bool
    active_users: int
    credentials: int
    active_credentials: int
    active_sessions: int


@router.get("/overview")
def tenant_overview(request: Request, engine: Database) -> TenantOverview:
    actor = administrator(request)
    settings = request.app.state.settings
    now = time()
    credentials = managed_credentials.c
    active_credential = credentials.revoked_at.is_(None) & (credentials.expires_at > now)
    with engine.connect() as conn:
        user_count = conn.scalar(select(func.count()).select_from(managed_identities)
                                 .where(managed_identities.c.active == 1)) or 0
        credential_count = conn.scalar(select(func.count()).select_from(managed_credentials)) or 0
        active_credentials = conn.scalar(select(func.count()).select_from(managed_credentials)
                                         .where(active_credential)) or 0
        active_sessions = conn.scalar(select(func.count()).select_from(browser_sessions.join(
            managed_credentials, browser_sessions.c.credential_id == credentials.id,
        )).where(active_credential, browser_sessions.c.tenant == actor.tenant,
                 browser_sessions.c.expires_at > now)) or 0
    return TenantOverview(tenant=actor.tenant, database=engine.dialect.name,
                          redis=request.app.state.storage.checks()["redis"], job_worker=settings.job_worker,
                          resource_governor=settings.resource_governor, browser_sessions=bool(settings.browser_session_origin),
                          role_approval_required=settings.identity_role_approval_required, active_users=user_count,
                          credentials=credential_count, active_credentials=active_credentials, active_sessions=active_sessions)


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


def issue(conn: Connection, principal: str, body: CredentialRequest,
          *, scope_version: int | None = None) -> IssuedCredential:
    user = user_row(conn, principal)
    if not user.active:
        raise HTTPException(409, "Managed user is inactive")
    ceiling = ROLE_SCOPES[user.role]
    scopes = ceiling if body.scopes is None else set(body.scopes)
    version = scope_version if scope_version is not None else (2 if scopes <= SCOPE_NAMES else 1)
    if version == 2 and not scopes <= ceiling:
        raise HTTPException(422, "Requested scopes exceed the current role")
    token = TOKEN_PREFIX + token_urlsafe(32)
    record = CredentialRecord(id=uuid4().hex, principal=principal, name=body.name,
                              expires_at=time() + body.lifetime_seconds, scopes=tuple(sorted(scopes)))
    conn.execute(managed_credentials.insert().values(**record.model_dump(), scope_version=version, digest=sha256(token.encode()).hexdigest()))
    return IssuedCredential(**record.model_dump(), token=token)


@router.post("/users/{principal}/credentials", status_code=201)
def create_credential(principal: Identifier, body: CredentialRequest,
                      request: Request, engine: Database) -> IssuedCredential:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        record = issue(conn, principal, body)
        event(conn, actor, "credential_created", record.id, owner=principal, scopes=record.scopes)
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
        previous = conn.execute(select(managed_credentials).where(managed_credentials.c.id == ident)).mappings().first()
        if previous is None:
            raise HTTPException(404, "Credential not found")
        user = user_row(conn, previous["principal"])
        ceiling = ROLE_SCOPES[user.role]
        original = previous["scopes"]
        try:
            prior = set(ScopeList.validate_python(original))
            if previous["scope_version"] == 2:
                prior.intersection_update(ceiling)
        except ValidationError:
            raise HTTPException(409, "Credential scope record is invalid") from None
        scopes = prior if body.scopes is None else set(body.scopes)
        if not scopes <= prior:
            raise HTTPException(409, "Rotation cannot expand credential scopes")
        principal = revoke(conn, ident, rotating=True)
        assert principal is not None
        record = issue(conn, principal, body.model_copy(update={"scopes": sorted(scopes)}),
                       scope_version=previous["scope_version"])
        event(conn, actor, "credential_rotated", ident, owner=principal, replacement=record.id)
        event(conn, actor, "credential_created", record.id, owner=principal, scopes=record.scopes)
        return record


@router.delete("/credentials/{ident}", status_code=204)
def revoke_credential(ident: CredentialId, request: Request, engine: Database) -> None:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        owner = revoke(conn, ident)
        if owner:
            event(conn, actor, "credential_revoked", ident, owner=owner)


@router.get("/events")
def history(request: Request, engine: Database, principal: Identifier | None = None) -> list[dict]:
    actor = administrator(request)
    document = identity_events.c.event
    query = select(document).where(document["actor"]["tenant"].as_string() == actor.tenant)
    if principal is not None:
        query = query.where((document["target"].as_string() == principal) | (document["owner"].as_string() == principal))
    with engine.connect() as conn:
        return list(conn.scalars(query.order_by(identity_events.c.occurred_at.desc(), identity_events.c.id).limit(100)))


class RoleChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: ManagedRole
    reason: Literal["assignment", "least_privilege", "incident_response", "correction"]


class RoleChangeAction(BaseModel):
    tenant: Identifier
    principal: Identifier
    current_role: ManagedRole
    role_revision: int
    proposed_role: ManagedRole
    reason: Literal["assignment", "least_privilege", "incident_response", "correction"]
    requester: Identifier
    created_at: float
    expires_at: float
    approval_required: bool

    def digest(self) -> str:
        raw = dumps(self.model_dump(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return sha256(raw.encode()).hexdigest()


class RoleChange(BaseModel):
    id: CredentialId
    action: RoleChangeAction
    request_digest: str
    status: Literal["pending", "approved", "rejected", "cancelled", "executed"]
    reviewer: Identifier | None = None
    reviewed_at: float | None = None
    executed_at: float | None = None


class RoleChangeTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def save_role_change(conn: Connection, record: RoleChange) -> None:
    conn.execute(update(identity_role_changes).where(identity_role_changes.c.id == record.id)
                 .values(record=record.model_dump()))


def apply_role_change(conn: Connection, actor: Principal, record: RoleChange) -> None:
    action = record.action
    current = user_row(conn, action.principal)
    if current.role_revision != action.role_revision or current.role != action.current_role:
        raise HTTPException(409, "Managed role changed after the request")
    now = time()
    conn.execute(update(managed_identities).where(managed_identities.c.principal == action.principal)
                 .values(role=action.proposed_role, role_revision=current.role_revision + 1))
    # Existing keys may already be distributed. Require deliberate reissuance after any change.
    conn.execute(update(managed_credentials).where(managed_credentials.c.principal == action.principal,
                                                   managed_credentials.c.revoked_at.is_(None))
                 .values(revoked_at=now))
    record.status, record.executed_at = "executed", now
    save_role_change(conn, record)
    event(conn, actor, "role_change_executed", action.principal, request_id=record.id,
          old_role=action.current_role, new_role=action.proposed_role, reason=action.reason)


@router.post("/users/{principal}/role-changes", status_code=201)
def request_role_change(principal: Identifier, body: RoleChangeRequest, request: Request,
                        engine: Database) -> RoleChange:
    actor = administrator(request)
    settings = request.app.state.settings
    with engine.begin() as conn:
        lock(conn)
        current = user_row(conn, principal)
        if current.role == body.role:
            raise HTTPException(409, "Managed user already has the requested role")
        now = time()
        action = RoleChangeAction(tenant=actor.tenant, principal=principal, current_role=current.role,
                                  role_revision=current.role_revision, proposed_role=body.role,
                                  reason=body.reason, requester=actor.principal,
                                  created_at=now, expires_at=now + 3600,
                                  approval_required=settings.identity_role_approval_required)
        record = RoleChange(id=uuid4().hex, action=action, request_digest=action.digest(), status="pending")
        conn.execute(identity_role_changes.insert().values(
            id=record.id, created_at=now, record=record.model_dump(),
        ))
        event(conn, actor, "role_change_requested", principal, request_id=record.id,
              request_digest=record.request_digest, old_role=current.role, new_role=body.role, reason=body.reason)
        if not action.approval_required:
            apply_role_change(conn, actor, record)
        return record


@router.get("/role-changes")
def role_changes(request: Request, engine: Database) -> list[RoleChange]:
    actor = administrator(request)
    with engine.connect() as conn:
        rows = conn.scalars(select(identity_role_changes.c.record)
                            .order_by(identity_role_changes.c.created_at.desc(), identity_role_changes.c.id)
                            .limit(100))
        records = [RoleChange.model_validate(row) for row in rows]
    return [record for record in records if record.action.tenant == actor.tenant]


@router.post("/role-changes/{ident}/{transition}")
def transition_role_change(ident: CredentialId, transition: Literal["approve", "reject", "cancel", "execute"],
                           body: RoleChangeTransition, request: Request, engine: Database) -> RoleChange:
    actor = administrator(request)
    with engine.begin() as conn:
        lock(conn)
        row = conn.scalar(select(identity_role_changes.c.record).where(identity_role_changes.c.id == ident))
        if row is None:
            raise HTTPException(404, "Role change not found")
        record = RoleChange.model_validate(row)
        action = record.action
        if action.tenant != actor.tenant:
            raise HTTPException(404, "Role change not found")
        if record.request_digest != action.digest() or body.request_digest != record.request_digest:
            raise HTTPException(409, "Role change digest mismatch")
        now = time()
        if action.expires_at <= now:
            raise HTTPException(409, "Role change request expired")

        if transition in {"approve", "reject"}:
            if action.requester == actor.principal:
                raise HTTPException(403, "Independent keyfile administrator required")
            if record.status != "pending":
                raise HTTPException(409, "Role change is no longer pending")
            record.status = "approved" if transition == "approve" else "rejected"
            record.reviewer, record.reviewed_at = actor.principal, now
        else:
            if action.requester != actor.principal:
                raise HTTPException(403, "Role change requester required")
            if transition == "execute":
                authority = request.app.state.auth_policy
                if (record.status != "approved" or record.reviewer == actor.principal
                        or not any(entry.principal == record.reviewer and entry.role == "administrator"
                                   and (entry.expires_at is None or entry.expires_at > now)
                                   for entry in authority.credentials)):
                    raise HTTPException(409, "Current independent approval required")
                apply_role_change(conn, actor, record)
                return record
            if record.status not in {"pending", "approved"}:
                raise HTTPException(409, "Role change cannot be cancelled")
            record.status = "cancelled"

        save_role_change(conn, record)
        event(conn, actor, f"role_change_{record.status}", action.principal, request_id=record.id)
        return record
