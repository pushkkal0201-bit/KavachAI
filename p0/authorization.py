"""Optional role-based access for an isolated tenant deployment."""

import hashlib
import hmac
from pathlib import Path
from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from config import Settings
from credential_scopes import legacy_allows, required_scope
from storage import service_metadata
from structured_output import parse_json

router = APIRouter(prefix="/v1/auth")
Role = Literal["administrator", "ml_engineer", "reviewer", "developer", "policy_manager", "auditor"]
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]
TENANT = "bound_tenant"


class Credential(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal: Identifier
    role: Role
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    expires_at: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class Principal(BaseModel):
    tenant: Identifier
    principal: Identifier
    role: Role
    _credential_id: str | None = PrivateAttr(default=None)
    _scopes: tuple[str, ...] = PrivateAttr(default=())
    _legacy_scopes: bool = PrivateAttr(default=False)

    def allows(self, method: str, path: str) -> bool:
        if not permitted(self.role, method, path):
            return False
        if self._credential_id is None or (method == "GET" and path in {"/v1/status", "/v1/auth/whoami"}):
            return True
        if self._legacy_scopes:
            return legacy_allows(self._scopes, method, path)
        scope = required_scope(method, path)
        if method == "POST" and path.rstrip("/") in {"/v1/media/audio/jobs", "/v1/media/video/jobs"}:
            return scope in self._scopes and "jobs:create" in self._scopes
        return scope is not None and scope in self._scopes


class AuthPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant: Identifier
    credentials: list[Credential] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def unique_credentials(self) -> "AuthPolicy":
        if len({entry.sha256 for entry in self.credentials}) != len(self.credentials):
            raise ValueError("Duplicate credential")
        return self

    def authenticate(self, token: str) -> Principal | None:
        if not 32 <= len(token) <= 256:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time()
        matches = [
            entry for entry in self.credentials
            if hmac.compare_digest(entry.sha256, digest) and (entry.expires_at is None or entry.expires_at > now)
        ]
        if not matches:
            return None
        entry = matches[0]
        return Principal(tenant=self.tenant, principal=entry.principal, role=entry.role)


def load_auth_policy(settings: Settings, engine: Engine, *, require_bound: bool = False) -> AuthPolicy | None:
    if settings.role_keyfile is None:
        try:
            with engine.connect() as conn:
                bound = conn.scalar(select(service_metadata.c.value).where(service_metadata.c.key == TENANT))
        except SQLAlchemyError:
            return None
        if bound:
            raise RuntimeError("Configured database requires role credentials")
        return None
    try:
        with Path(settings.role_keyfile).open("rb") as config:
            raw = config.read(65537)
        if len(raw) > 65536:
            raise ValueError("Role file too large")
        policy = AuthPolicy.model_validate(parse_json(raw))
    except (OSError, ValueError, RecursionError):
        raise RuntimeError("Configured role credentials could not be loaded") from None
    with engine.begin() as conn:
        conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))
        bound = conn.scalar(select(service_metadata.c.value).where(service_metadata.c.key == TENANT))
        if bound is None:
            if require_bound:
                raise RuntimeError("Shared tenant database requires an existing owner binding")
            conn.execute(service_metadata.insert().values(key=TENANT, value=policy.tenant))
        elif bound != policy.tenant:
            raise RuntimeError("Database is bound to a different tenant deployment")
    return policy


def permitted(role: Role, method: str, path: str) -> bool:
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "v1":
        return False
    resource = parts[1]
    if role == "administrator" or (method == "GET" and path in {"/v1/status", "/v1/auth/whoami"}):
        return True
    if resource in {"activity", "audit-timeline", "integrations", "release-evidence"}:
        readers = {
            "activity": {"developer", "reviewer", "auditor"},
            "audit-timeline": {"auditor"},
            "integrations": {"developer", "auditor"},
            "release-evidence": {"auditor"},
        }
        return method == "GET" and role in readers[resource]
    if role == "auditor":
        return method == "GET" and resource in {
            "decisions", "models", "model-lifecycle", "deployments", "reviews", "guardrails", "evaluations", "drift", "operations", "policies",
        }
    if role == "reviewer":
        if method == "GET":
            return resource in {"decisions", "reviews", "media", "policies"}
        return method == "POST" and len(parts) == 4 and (
            (resource == "reviews" and parts[-1] == "resolve")
            or (resource == "decisions" and parts[-1] == "replay")
        )
    if role == "policy_manager":
        return (
            resource == "policies" and (method in {"GET", "PUT"} or (method == "POST" and len(parts) == 2))
        ) or (path == "/v1/risk/assess" and method == "POST")
    if role == "ml_engineer":
        return resource in {"models", "model-lifecycle", "deployments", "evaluations", "drift", "operations"} and method in {"GET", "POST", "PUT"}
    return resource in {
        "moderate", "classify", "jobs", "media", "privacy", "guardrails", "decisions",
    } and method in {"GET", "POST", "DELETE"} and not (
        resource == "guardrails" and len(parts) == 5 and parts[-1] == "approval"
    )


class Caller(Principal):
    credential_id: str | None = None
    scopes: tuple[str, ...] | None = None


@router.get("/whoami", response_model_exclude_none=True)
def whoami(request: Request) -> Caller:
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None:
        raise HTTPException(404, "Role-based access is unavailable")
    return Caller(**principal.model_dump(), credential_id=principal._credential_id,
                  scopes=principal._scopes if principal._credential_id is not None else None)
