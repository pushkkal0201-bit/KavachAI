"""Transactional advisory ONNX deployment configuration and audit history."""

import hmac
from time import time
from uuid import uuid4
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.engine import Connection, RowMapping
from sqlalchemy.exc import IntegrityError

from artifacts import AuditKey, Digest, signature
from authorization import Identifier, Principal
from evaluation_api import RunId
from model_lifecycle import actor, check_file, evidence, load_version, lock
from reviews import Database
from storage import artifacts, deployment_events, deployments, model_version_events

router = APIRouter(prefix="/v1/deployments", tags=["Deployment Guardian"])
State = Literal[
    "DRAFT", "EVALUATION_REQUIRED", "APPROVAL_REQUIRED", "APPROVED_FOR_SHADOW", "SHADOW_ACTIVE",
    "CANARY_READY", "CANARY_ACTIVE", "PAUSED", "PROMOTION_PENDING", "ACTIVE", "ROLLBACK_PENDING",
    "ROLLED_BACK", "ABORTED", "RETIRED",
]
Action = Literal[
    "request_evaluation", "bind_evaluation", "bind_approval", "start_shadow", "prepare_canary",
    "advance", "pause", "abort", "rollback", "retire",
]
SOURCES: dict[Action, set[State]] = {
    "request_evaluation": {"DRAFT"}, "bind_evaluation": {"EVALUATION_REQUIRED"},
    "bind_approval": {"APPROVAL_REQUIRED"}, "start_shadow": {"APPROVED_FOR_SHADOW"},
    "prepare_canary": {"SHADOW_ACTIVE"}, "advance": {"CANARY_READY", "CANARY_ACTIVE"},
    "pause": {"SHADOW_ACTIVE", "CANARY_ACTIVE"},
    "abort": {"DRAFT", "EVALUATION_REQUIRED", "APPROVAL_REQUIRED", "APPROVED_FOR_SHADOW",
              "SHADOW_ACTIVE", "CANARY_READY", "CANARY_ACTIVE", "PAUSED"},
    "rollback": {"SHADOW_ACTIVE", "CANARY_READY", "CANARY_ACTIVE", "PAUSED"},
    "retire": {"ABORTED", "ROLLED_BACK"},
}
TARGETS: dict[Action, State] = {
    "request_evaluation": "EVALUATION_REQUIRED", "bind_evaluation": "APPROVAL_REQUIRED",
    "bind_approval": "APPROVED_FOR_SHADOW", "start_shadow": "SHADOW_ACTIVE",
    "prepare_canary": "CANARY_READY", "advance": "CANARY_ACTIVE", "pause": "PAUSED",
    "abort": "ABORTED", "rollback": "ROLLED_BACK", "retire": "RETIRED",
}
ADMIN_ACTIONS = {"bind_approval", "start_shadow", "prepare_canary", "advance", "pause", "abort", "rollback", "retire"}
RUNNING = {"SHADOW_ACTIVE", "CANARY_ACTIVE"}
AUTO_PAUSES = Counter("kavach_deployment_auto_pauses_total", "Advisory deployments paused by health criteria")
Percent = Annotated[int, Field(strict=True, ge=1, le=100)]


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    champion: Digest
    candidate: Digest
    environment: Literal["local", "staging", "production"]
    stages: list[Percent] = Field(min_length=1, max_length=10)
    shadow_percent: Percent = 1
    min_samples: int = Field(default=20, ge=1, le=100_000)
    max_failure_rate: float = Field(default=0.05, ge=0, le=1)
    max_disagreement_rate: float = Field(default=0.25, ge=0, le=1)
    max_mean_seconds: float = Field(default=2, gt=0, le=60)

    @model_validator(mode="after")
    def validate_pair(self) -> "Config":
        if self.champion == self.candidate or sorted(set(self.stages)) != self.stages:
            raise ValueError("Use distinct model versions and strictly increasing stages")
        return self


class Deployment(BaseModel):
    id: RunId
    tenant: Identifier
    family: Identifier
    config: Config
    revision: int = 1
    state: State = "DRAFT"
    stage: int | None = None
    champion_evaluation: RunId | None = None
    candidate_evaluation: RunId | None = None
    comparison: RunId | None = None
    approval: RunId | None = None
    rollback_target: Digest
    created_at: float
    updated_at: float
    serving_changed: Literal[False] = False


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: RunId
    expected_revision: int = Field(ge=1)
    action: Action
    reason: str = Field(min_length=1, max_length=400)
    reference: RunId | None = None


class Metrics(BaseModel):
    scored: int = 0
    disagreed: int = 0
    failed: int = 0
    inconclusive: int = 0
    elapsed_seconds: float = 0


class Health(BaseModel):
    status: Literal["missing", "insufficient", "degraded", "healthy"]
    observations: Metrics
    reasons: list[str]
    revision: int | None = None
    available_actions: list[Action] = Field(default_factory=list)


def assess(config: Config, metrics: Metrics) -> Health:
    total = metrics.scored + metrics.failed + metrics.inconclusive
    reasons = []
    if not total:
        return Health(status="missing", observations=metrics, reasons=["No observations for this revision"])
    if total < config.min_samples:
        return Health(status="insufficient", observations=metrics, reasons=["Minimum sample count has not been reached"])
    if metrics.failed / total > config.max_failure_rate:
        reasons.append("Candidate failure rate exceeds budget")
    if metrics.elapsed_seconds / total > config.max_mean_seconds:
        reasons.append("Mean elapsed time exceeds budget")
    if metrics.scored and metrics.disagreed / metrics.scored > config.max_disagreement_rate:
        reasons.append("Disagreement rate exceeds budget")
    if reasons:
        return Health(status="degraded", observations=metrics, reasons=reasons)
    if metrics.scored < config.min_samples:
        return Health(status="insufficient", observations=metrics, reasons=["Too few comparable predictions"])
    return Health(status="healthy", observations=metrics, reasons=[])


def read_row(conn: Connection, ident: str, tenant: str) -> RowMapping:
    row = conn.execute(select(deployments).where(
        deployments.c.id == ident, deployments.c.tenant == tenant,
    )).mappings().first()
    if row is None:
        raise HTTPException(404, "Deployment not found")
    return row


def verify_event(row: RowMapping, key: bytes) -> dict:
    event = row["event"]
    if (event.get("id") != row["deployment_id"] or event.get("revision") != row["revision"]
            or event.get("operation_id") != row["operation_id"]
            or not hmac.compare_digest(signature(event, key), row["signature"])):
        raise HTTPException(409, "Deployment event signature verification failed")
    return event


def read_current(conn: Connection, row: RowMapping, key: bytes) -> Deployment:
    event_row = conn.execute(select(deployment_events).where(
        deployment_events.c.deployment_id == row["id"], deployment_events.c.revision == row["revision"],
    )).mappings().one_or_none()
    if event_row is None or verify_event(event_row, key)["snapshot"] != row["snapshot"]:
        raise HTTPException(409, "Deployment snapshot verification failed")
    item = Deployment.model_validate(row["snapshot"])
    if (item.id, item.tenant, item.config.champion, item.config.candidate, item.revision) != (
        row["id"], row["tenant"], row["champion"], row["candidate"], row["revision"],
    ):
        raise HTTPException(409, "Deployment snapshot identity mismatch")
    return item


def write_event(
    conn: Connection, item: Deployment, operation: str, data: dict, current: Principal | None,
    key: bytes, observed: Health | None = None,
) -> None:
    provenance = current.model_dump() if current else {"principal": "deployment-health", "role": "system", "tenant": item.tenant}
    event = {
        "id": item.id, "revision": item.revision, "operation_id": operation, "actor": provenance,
        "snapshot": item.model_dump(mode="json"), "transition": data,
        "prior_health": observed.model_dump(mode="json") if observed else None,
    }
    conn.execute(deployment_events.insert().values(
        deployment_id=item.id, revision=item.revision, operation_id=operation, event=event,
        signature=signature(event, key),
    ))


def approval_or_comparison(conn: Connection, digest: str, action: str, reference: str | None, key: bytes) -> dict:
    rows = conn.execute(select(model_version_events).where(model_version_events.c.sha256 == digest,
    )).mappings()
    for row in rows:
        event = row["event"]
        if event.get("action") != action:
            continue
        ident = event["payload"].get("comparison_id") if action == "compared" else row["id"]
        if ident == reference:
            if (event["id"] != row["id"] or event["sha256"] != digest
                    or not hmac.compare_digest(signature(event, key), row["signature"])):
                raise HTTPException(409, "Referenced model event signature is invalid")
            return event
    raise HTTPException(409, "Matching signed model event required")


@router.post("", status_code=201)
def create(body: Config, request: Request, engine: Database, key: AuditKey) -> Deployment:
    current = actor(request, "administrator", "ml_engineer")
    try:
        with engine.begin() as conn:
            lock(conn)
            champion, candidate = (load_version(conn, digest) for digest in (body.champion, body.candidate))
            if (champion.card.family != candidate.card.family or champion.status in {"retired", "revoked", "rejected", "expired"}
                    or candidate.status in {"retired", "revoked", "rejected", "expired"}):
                raise HTTPException(409, "Eligible versions from the same family are required")
            now = time()
            item = Deployment(id=uuid4().hex, tenant=current.tenant, family=candidate.card.family, config=body,
                              rollback_target=body.champion, created_at=now, updated_at=now)
            conn.execute(deployments.insert().values(
                id=item.id, tenant=item.tenant, champion=body.champion, candidate=body.candidate,
                revision=item.revision, snapshot=item.model_dump(mode="json"), metrics=Metrics().model_dump(),
            ))
            write_event(conn, item, uuid4().hex, {"action": "create"}, current, key)
            return item
    except IntegrityError:
        raise HTTPException(409, "A deployment for this model pair already exists") from None


@router.get("")
def listing(request: Request, engine: Database, key: AuditKey) -> list[Deployment]:
    current = actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        rows = conn.execute(select(deployments).where(deployments.c.tenant == current.tenant
                                                     ).order_by(deployments.c.id).limit(100)).mappings().all()
        return [read_current(conn, row, key) for row in rows]


@router.get("/{ident}")
def detail(ident: RunId, request: Request, engine: Database, key: AuditKey) -> Deployment:
    current = actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        return read_current(conn, read_row(conn, ident, current.tenant), key)


@router.get("/{ident}/health")
def health(ident: RunId, request: Request, engine: Database, key: AuditKey) -> Health:
    current = actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        row = read_row(conn, ident, current.tenant)
        item = read_current(conn, row, key)
        metrics = Metrics.model_validate(row["metrics"])
        if item.state in RUNNING:
            candidate = load_version(conn, item.config.candidate)
            if candidate.status != "advisory_approved" or not runtime_matches(request, item):
                observed = Health(status="degraded", observations=metrics,
                                  reasons=["Advisory runtime or approval unavailable"])
            else:
                observed = assess(item.config, metrics)
        else:
            observed = assess(item.config, metrics)
        observed.revision = item.revision
        unavailable = set()
        if observed.status != "healthy":
            unavailable.add("prepare_canary")
            if item.state == "CANARY_ACTIVE":
                unavailable.add("advance")
        if item.stage is not None and item.stage + 1 >= len(item.config.stages):
            unavailable.add("advance")
        observed.available_actions = [
            action for action, states in SOURCES.items()
            if item.state in states and action not in unavailable and current.role != "auditor"
            and (action not in ADMIN_ACTIONS or current.role == "administrator")
        ]
        return observed


@router.get("/{ident}/events")
def history(ident: RunId, request: Request, engine: Database, key: AuditKey) -> list[dict]:
    current = actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        item = read_current(conn, read_row(conn, ident, current.tenant), key)
        rows = conn.execute(select(deployment_events).where(deployment_events.c.deployment_id == ident)
                            .order_by(deployment_events.c.revision)).mappings().all()
        if [row["revision"] for row in rows] != list(range(1, item.revision + 1)):
            raise HTTPException(409, "Deployment event history is incomplete")
        return [{"event": verify_event(row, key), "verified": True} for row in rows]


def champion_loaded(request: Request, item: Deployment) -> bool:
    runtime = request.app.state.inference
    return (request.app.state.settings.model_sha256 == item.config.champion
            and runtime.classifier.pipeline is not None)


def runtime_matches(request: Request, item: Deployment) -> bool:
    runner = getattr(request.app.state, "shadow", None)
    return (champion_loaded(request, item) and runner is not None
            and (runner.primary, runner.candidate) == (item.config.champion, item.config.candidate))


@router.post("/{ident}/transitions")
def transition(ident: RunId, body: Transition, request: Request, engine: Database, key: AuditKey) -> Deployment:
    roles = ("administrator",) if body.action in ADMIN_ACTIONS else ("administrator", "ml_engineer")
    current = actor(request, *roles)
    data = body.model_dump(mode="json")
    with engine.begin() as conn:
        lock(conn)
        row = read_row(conn, ident, current.tenant)
        item = read_current(conn, row, key)
        prior = conn.execute(select(deployment_events).where(
            deployment_events.c.deployment_id == ident, deployment_events.c.operation_id == body.operation_id,
        ).order_by(deployment_events.c.revision.desc()).limit(1)).mappings().first()
        if prior is not None:
            event = verify_event(prior, key)
            if event["transition"] != data or event["actor"] != current.model_dump():
                raise HTTPException(409, "Operation ID already used")
            return Deployment.model_validate(event["snapshot"])
        if item.revision != body.expected_revision or item.state not in SOURCES[body.action]:
            raise HTTPException(409, "Deployment revision or state conflict")
        action = body.action
        observed = assess(item.config, Metrics.model_validate(row["metrics"]))
        if action in {"bind_evaluation", "bind_approval", "start_shadow", "prepare_canary", "advance", "rollback"}:
            conn.execute(select(artifacts.c.sha256).where(
                artifacts.c.sha256.in_([item.config.champion, item.config.candidate]),
            ).order_by(artifacts.c.sha256).with_for_update()).all()
            champion = load_version(conn, item.config.champion)
            if champion.status in {"retired", "revoked", "expired", "rejected"}:
                raise HTTPException(409, "Champion or rollback target is ineligible")
            check_file(request, champion.artifact)
        if action in {"bind_evaluation", "bind_approval", "start_shadow", "prepare_canary", "advance"}:
            candidate = load_version(conn, item.config.candidate)
            if candidate.status in {"retired", "revoked", "expired", "rejected"}:
                raise HTTPException(409, "Candidate is ineligible")
            check_file(request, candidate.artifact)
            if action != "bind_evaluation" and candidate.status != "advisory_approved":
                raise HTTPException(409, "Current independent advisory approval is required")
        if action == "bind_evaluation":
            for version in (champion, candidate):
                evidence(conn, version.card.evaluation_id, version.card.sha256, version.artifact.revision)
            comparison = approval_or_comparison(conn, item.config.candidate, "compared", body.reference, key)["payload"]
            if (comparison["baseline_sha256"] != item.config.champion
                    or comparison["baseline_evaluation_id"] != champion.card.evaluation_id
                    or comparison["candidate_evaluation_id"] != candidate.card.evaluation_id):
                raise HTTPException(409, "Comparison does not match deployment versions")
            item.comparison = body.reference
            item.champion_evaluation = champion.card.evaluation_id
            item.candidate_evaluation = candidate.card.evaluation_id
        elif action == "bind_approval":
            approval = approval_or_comparison(conn, item.config.candidate, "approve_advisory", body.reference, key)
            if (approval["actor"]["tenant"] != item.tenant or approval["actor"]["principal"] == candidate.submitter
                    or approval["payload"]["expires_at"] != candidate.expires_at):
                raise HTTPException(409, "Approval does not match the current independent review")
            item.approval = body.reference
        elif action in {"start_shadow", "prepare_canary", "advance"}:
            approval_or_comparison(conn, item.config.candidate, "approve_advisory", item.approval, key)
            if item.config.environment == "production" or not runtime_matches(request, item):
                raise HTTPException(409, "A matching local advisory runtime is required")
            if action == "prepare_canary":
                comparison = approval_or_comparison(conn, item.config.candidate, "compared", item.comparison, key)
                if comparison["payload"]["status"] != "no_detected_regression":
                    raise HTTPException(409, "Canary requires conclusive comparison within regression budgets")
            if action == "prepare_canary" or (action == "advance" and item.stage is not None):
                if observed.status != "healthy":
                    raise HTTPException(409, f"Deployment health is {observed.status}")
            if action == "advance":
                stage = 0 if item.stage is None else item.stage + 1
                if stage >= len(item.config.stages):
                    raise HTTPException(409, "Final advisory stage reached; serving promotion is disabled")
                item.stage = stage
        elif action == "rollback":
            if not champion_loaded(request, item):
                raise HTTPException(409, "Configured champion runtime is unavailable for advisory rollback")
            item.state = "ROLLBACK_PENDING"
            item.revision += 1
            item.updated_at = time()
            write_event(conn, item, body.operation_id, data, current, key, observed)
        item.state = TARGETS[action]
        item.revision += 1
        item.updated_at = time()
        if item.state != "CANARY_ACTIVE":
            item.stage = None
        write_event(conn, item, body.operation_id, data, current, key, observed)
        conn.execute(update(deployments).where(deployments.c.id == ident).values(
            snapshot=item.model_dump(mode="json"), revision=item.revision, metrics=Metrics().model_dump(),
        ))
        return item


def runtime_pair(conn: Connection, champion: str, candidate: str) -> RowMapping | None:
    return conn.execute(select(deployments).where(
        deployments.c.champion == champion, deployments.c.candidate == candidate,
    )).mappings().first()


def sampling_config(conn: Connection, champion: str, candidate: str, key: bytes | None) -> tuple[bool, Deployment | None]:
    row = runtime_pair(conn, champion, candidate)
    if row is None:
        return False, None
    if key is None:
        return True, None
    item = read_current(conn, row, key)
    return True, item if item.state in RUNNING else None


def record_observation(conn: Connection, item: Deployment, outcome: str, disagreed: bool, elapsed: float, key: bytes) -> bool:
    """Discard observations that finished after their deployment stage changed."""
    row = read_row(conn, item.id, item.tenant)
    if row["revision"] != item.revision:
        return False
    item = read_current(conn, row, key)
    metrics = Metrics.model_validate(row["metrics"])
    if outcome == "scored":
        metrics.scored += 1
    elif outcome == "failed":
        metrics.failed += 1
    else:
        metrics.inconclusive += 1
    metrics.disagreed += int(disagreed)
    metrics.elapsed_seconds += elapsed
    observed = assess(item.config, metrics)
    if observed.status == "degraded":
        item.state = "PAUSED"
        item.stage = None
        item.revision += 1
        item.updated_at = time()
        write_event(conn, item, uuid4().hex, {"action": "auto_pause", "health": observed.model_dump()}, None, key)
    conn.execute(update(deployments).where(deployments.c.id == item.id).values(
        snapshot=item.model_dump(mode="json"), revision=item.revision, metrics=metrics.model_dump(),
    ))
    return observed.status == "degraded"
