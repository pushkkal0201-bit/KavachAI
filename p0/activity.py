"""Read-only projections of persisted moderation and governance records."""

import hmac
from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, func, literal, or_, select, union_all

from artifacts import signature
from authorization import Principal
from config import Settings
from reviews import Database
from storage import (
    artifact_audit, decisions, deployment_events, identity_events, model_version_events,
    policies, policy_approvals, review_resolution_events, webhook_deliveries,
)
from unified import DecisionId, Passport, Source, verify_record

router = APIRouter(prefix="/v1")
Limit = Annotated[int, Query(ge=1, le=100)]
Timestamp = Annotated[float, Query(ge=0, allow_inf_nan=False)]
Cursor = Annotated[str, Query(min_length=1, max_length=128)]


class Position(BaseModel):
    at: float = Field(ge=0, allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-z0-9:]{1,80}$")


def page(query, stamp, identity, start, end, before, limit):
    if start is not None:
        query = query.where(stamp >= start)
    if end is not None:
        query = query.where(stamp <= end)
    if start is not None and end is not None and start > end:
        raise HTTPException(422, "Start must precede end")
    if before is not None:
        try:
            at, ident = before.split(",", 1)
            cursor = Position(at=at, id=ident)
        except ValueError:
            raise HTTPException(422, "Invalid cursor") from None
        query = query.where(or_(stamp < cursor.at, and_(stamp == cursor.at, identity < cursor.id)))
    return query.order_by(stamp.desc(), identity.desc()).limit(limit + 1)


def next_cursor(rows, limit):
    return f"{rows[limit - 1].at},{rows[limit - 1].id}" if len(rows) > limit else None


class ActivityItem(BaseModel):
    id: DecisionId
    at: float
    modalities: list[Source]
    decision: str
    policy_id: str | None
    signature_status: str


class ActivityPage(BaseModel):
    items: list[ActivityItem]
    next_cursor: str | None


@router.get("/activity", response_model=ActivityPage)
def activity(
    request: Request, engine: Database, limit: Limit = 25, before: Cursor | None = None,
    start: Timestamp | None = None, end: Timestamp | None = None, modality: Source | None = None,
    policy_id: DecisionId | None = None, decision: Literal["ALLOW", "REVIEW", "BLOCK"] | None = None,
    decision_id: DecisionId | None = None,
) -> ActivityPage:
    record = decisions.c.record
    query = select(decisions.c.id, decisions.c.created_at.label("at"), record)
    if modality is not None:
        items = (func.json_array_elements(record["evidence"]).table_valued("value")
                 if engine.dialect.name == "postgresql"
                 else func.json_each(record["evidence"]).table_valued("value"))
        source = (items.c.value.op("->>")("source") if engine.dialect.name == "postgresql"
                  else func.json_extract(items.c.value, "$.source"))
        query = query.where(select(literal(1)).select_from(items).where(source == modality).correlate(decisions).exists())
    if policy_id is not None:
        query = query.where(record["policy_snapshot"]["id"].as_string() == policy_id)
    if decision is not None:
        query = query.where(record["assessment"]["decision"].as_string() == decision)
    if decision_id is not None:
        query = query.where(decisions.c.id == decision_id)
    with engine.connect() as conn:
        rows = conn.execute(page(query, decisions.c.created_at, decisions.c.id, start, end, before, limit)).all()
    output = []
    for row in rows[:limit]:
        status = verify_record(row.id, row.record, request.app.state.decision_signer).status
        if status == "invalid":
            raise HTTPException(409, "Decision record integrity check failed")
        passport = Passport.model_validate(row.record)
        output.append(ActivityItem(id=row.id, at=row.at, modalities=[entry.source for entry in passport.evidence],
                                   decision=passport.assessment.decision, signature_status=status,
                                   policy_id=passport.policy_snapshot.id if passport.policy_snapshot else None))
    return ActivityPage(items=output, next_cursor=next_cursor(rows, limit))


AuditType = Literal["artifact", "model", "deployment", "policy_version", "policy_approval", "review", "identity"]


class AuditItem(BaseModel):
    id: str
    at: float
    kind: AuditType
    action: str
    resource: str
    actor: str | None
    tenant: str | None
    integrity: Literal["verified", "unsigned", "key_unavailable", "invalid"]


class AuditPage(BaseModel):
    items: list[AuditItem]
    next_cursor: str | None


def json_events(table, kind, ident, at, resource, action, actor, tenant, signed):
    return select(
        (literal(kind + ":") + ident).label("id"), at.label("at"), literal(kind).label("kind"),
        resource.label("resource"), action.label("action"), actor.label("actor"), tenant.label("tenant"),
        (table.c.event if signed else literal(None)).label("document"),
        (table.c.signature if signed else literal(None)).label("signature"),
    )


@router.get("/audit-timeline", response_model=AuditPage)
def audit_timeline(
    request: Request, engine: Database, limit: Limit = 25, before: Cursor | None = None,
    start: Timestamp | None = None, end: Timestamp | None = None, kind: AuditType | None = None,
) -> AuditPage:
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None or principal.role not in {"administrator", "auditor"}:
        raise HTTPException(403, "Named audit role required")
    artifact = artifact_audit.c
    model = model_version_events.c
    deploy = deployment_events.c
    review = review_resolution_events.c
    approval = policy_approvals.c
    identity = identity_events.c
    def governance(table, event_kind, ident, resource, action, at):
        event = table.c.event
        tenant = event["actor"]["tenant"].as_string()
        return json_events(table, event_kind, ident, at, resource, action,
                           event["actor"]["principal"].as_string(), tenant, True).where(tenant == principal.tenant)

    sources = union_all(
        json_events(artifact_audit, "artifact", artifact.id, artifact.event["occurred_at"].as_float(),
                    artifact.sha256, artifact.event["operation"].as_string(), literal(None), literal(None), True),
        governance(model_version_events, "model", model.id, model.sha256,
                   model.event["action"].as_string(), model.event["occurred_at"].as_float()),
        governance(deployment_events, "deployment", deploy.event["operation_id"].as_string()
                   + literal(":") + deploy.revision.cast(String), deploy.deployment_id,
                   deploy.event["transition"]["action"].as_string(), deploy.event["snapshot"]["updated_at"].as_float()),
        select(literal("policy_version:") + policies.c.id, policies.c.created_at, literal("policy_version"),
               policies.c.id, literal("created"), policies.c.created_by, policies.c.created_tenant,
               literal(None), literal(None)),
        select(literal("policy_approval:") + approval.policy_id, approval.resolved_at, literal("policy_approval"),
               approval.policy_id, approval.status, approval.resolved_by, literal(None), literal(None), literal(None)),
        json_events(review_resolution_events, "review", review.review_id, review.event["occurred_at"].as_float(),
                    review.review_id, review.event["outcome"].as_string(), review.event["actor"]["principal"].as_string(),
                    review.tenant, False).where(review.tenant == principal.tenant),
        json_events(identity_events, "identity", identity.id, identity.occurred_at,
                    identity.event["target"].as_string(), identity.event["action"].as_string(),
                    identity.event["actor"]["principal"].as_string(),
                    identity.event["actor"]["tenant"].as_string(), False)
        .where(identity.event["actor"]["tenant"].as_string() == principal.tenant),
    ).subquery()
    query = select(sources)
    if kind is not None:
        query = query.where(sources.c.kind == kind)
    with engine.connect() as conn:
        rows = conn.execute(page(query, sources.c.at, sources.c.id, start, end, before, limit)).all()
    settings: Settings = request.app.state.settings
    key = settings.audit_key.get_secret_value().encode() if settings.audit_key else None
    items = []
    for row in rows[:limit]:
        integrity: Literal["verified", "unsigned", "key_unavailable", "invalid"] = "unsigned"
        if row.signature is not None:
            integrity = "key_unavailable"
            if key is not None:
                id_field = "operation_id" if row.kind == "deployment" else "id"
                resource_field = "id" if row.kind == "deployment" else "sha256"
                valid = (row.document.get(id_field) == row.id.split(":")[1]
                         and row.document.get(resource_field) == row.resource
                         and hmac.compare_digest(signature(row.document, key), row.signature))
                integrity = "verified" if valid else "invalid"
        items.append(AuditItem(id=row.id, at=row.at, kind=row.kind, action=row.action, resource=row.resource,
                               actor=row.actor, tenant=row.tenant, integrity=integrity))
    return AuditPage(items=items, next_cursor=next_cursor(rows, limit))


class Delivery(BaseModel):
    id: str
    status: str
    attempts: int
    available_at: float
    expires_at: float


class Integrations(BaseModel):
    openapi: str = "/openapi.json"
    documentation: str = "/docs"
    named_credentials: bool
    webhook_configured: bool
    webhook_worker_enabled: bool
    deliveries: list[Delivery]


@router.get("/integrations", response_model=Integrations)
def integrations(request: Request, engine: Database, limit: Limit = 25) -> Integrations:
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None or principal.role not in {"administrator", "developer", "auditor"}:
        raise HTTPException(403, "Named integration role required")
    settings: Settings = request.app.state.settings
    delivery = webhook_deliveries.c
    with engine.connect() as conn:
        rows = conn.execute(select(delivery.id, delivery.status, delivery.attempts, delivery.available_at,
                                   delivery.expires_at).where(delivery.expires_at > time()).order_by(delivery.available_at.desc(), delivery.id.desc())
                            .limit(limit)).mappings().all() if principal.role != "developer" else []
    configured = bool(settings.decision_webhook_url and settings.decision_webhook_secret)
    return Integrations(named_credentials=True, webhook_configured=configured,
                        webhook_worker_enabled=configured and settings.job_worker,
                        deliveries=[Delivery.model_validate(row) for row in rows])
