"""Immutable review policies and reproducible advisory risk decisions."""
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from artifacts import AuditKey
from authorization import Principal
from guardrails import Signal
from reviews import Database
from storage import policies, policy_approvals, service_metadata

router = APIRouter(prefix="/v1")
PolicyId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Weight = Annotated[int, Field(ge=0, le=100, strict=True)]
ACTIVE = "active_review_policy"


class PolicySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weights: dict[Signal, Weight] = Field(min_length=1)
    escalation_threshold: int = Field(ge=1, le=400, strict=True)


class PolicyVersion(PolicySpec):
    id: PolicyId
    created_at: float


def read_version(conn: Connection, policy_id: str) -> PolicyVersion:
    row = conn.execute(select(policies).where(policies.c.id == policy_id)).first()
    if row is None:
        raise HTTPException(404, "Policy version not found")
    return PolicyVersion(id=row.id, created_at=row.created_at, **row.spec)


@router.post("/policies", status_code=201)
def create_policy(body: PolicySpec, engine: Database, request: Request) -> PolicyVersion:
    ident, created_at = uuid4().hex, time()
    actor: Principal | None = getattr(request.state, "principal", None)
    with engine.begin() as conn:
        conn.execute(policies.insert().values(
            id=ident, spec=body.model_dump(), created_at=created_at,
            created_by=actor.principal if actor else None, created_tenant=actor.tenant if actor else None,
        ))
    return PolicyVersion(id=ident, created_at=created_at, **body.model_dump())


@router.get("/policies")
def list_policies(engine: Database) -> list[PolicyVersion]:
    with engine.connect() as conn:
        rows = conn.execute(select(policies).order_by(
            policies.c.created_at.desc(), policies.c.id.desc(),
        ).limit(100))
        return [PolicyVersion(id=row.id, created_at=row.created_at, **row.spec) for row in rows]


@router.get("/policies/{policy_id}")
def get_policy(policy_id: PolicyId, engine: Database) -> PolicyVersion:
    with engine.connect() as conn:
        return read_version(conn, policy_id)


class PolicyApproval(BaseModel):
    status: Literal["approved", "rejected"]


class ApprovalRecord(PolicyApproval):
    policy_id: PolicyId
    resolved_by: str
    resolved_at: float


@router.get("/policies/{policy_id}/approval")
def read_approval(policy_id: PolicyId, engine: Database) -> ApprovalRecord | None:
    with engine.connect() as conn:
        read_version(conn, policy_id)
        row = conn.execute(select(policy_approvals).where(
            policy_approvals.c.policy_id == policy_id,
        )).mappings().first()
        return ApprovalRecord.model_validate(row) if row else None


@router.post("/policies/{policy_id}/approval", status_code=201)
def approve_policy(
    policy_id: PolicyId, body: PolicyApproval, request: Request, engine: Database, key: AuditKey,
) -> ApprovalRecord:
    principal: Principal | None = getattr(request.state, "principal", None)
    with engine.begin() as conn:
        conn.execute(update(service_metadata).where(
            service_metadata.c.key == "job_queue_lock",
        ).values(value="1"))
        read_version(conn, policy_id)
        author = conn.scalar(select(policies.c.created_by).where(policies.c.id == policy_id))
        if principal is not None and author == principal.principal:
            raise HTTPException(403, "Independent policy reviewer required")
        row = conn.execute(select(policy_approvals).where(
            policy_approvals.c.policy_id == policy_id,
        )).mappings().first()
        if row:
            record = ApprovalRecord.model_validate(row)
            if record.status != body.status:
                raise HTTPException(409, "Policy version already resolved")
            return record
        record = ApprovalRecord(
            policy_id=policy_id, status=body.status,
            resolved_by=principal.principal if principal else "operator", resolved_at=time(),
        )
        conn.execute(policy_approvals.insert().values(**record.model_dump(mode="json")))
        return record


class PolicyComparison(BaseModel):
    baseline: PolicyId
    candidate: PolicyId
    weight_changes: dict[Signal, int]
    escalation_threshold_change: int


@router.get("/policies/{policy_id}/compare/{candidate_id}")
def compare_policy(policy_id: PolicyId, candidate_id: PolicyId, engine: Database) -> PolicyComparison:
    with engine.connect() as conn:
        baseline = read_version(conn, policy_id)
        candidate = read_version(conn, candidate_id)
    changes = {
        signal: candidate.weights.get(signal, 0) - baseline.weights.get(signal, 0)
        for signal in baseline.weights.keys() | candidate.weights.keys()
    }
    return PolicyComparison(
        baseline=baseline.id, candidate=candidate.id,
        weight_changes={signal: delta for signal, delta in changes.items() if delta},
        escalation_threshold_change=candidate.escalation_threshold - baseline.escalation_threshold,
    )


@router.put("/policies/{policy_id}/activate")
def activate_policy(policy_id: PolicyId, request: Request, engine: Database) -> PolicyVersion:
    with engine.begin() as conn:
        policy = read_version(conn, policy_id)
        if request.app.state.settings.policy_approval_required:
            approval = conn.scalar(select(policy_approvals.c.status).where(
                policy_approvals.c.policy_id == policy_id,
            ))
            if approval != "approved":
                raise HTTPException(409, "Approved policy version required")
        conn.execute(update(service_metadata).where(
            service_metadata.c.key == ACTIVE
        ).values(value=policy.id))
    return policy


class AssessmentRequest(BaseModel):
    signals: list[Signal] = Field(default_factory=list, max_length=16)
    policy_id: PolicyId | None = None


class RiskAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    priority: Literal["standard", "escalated"]
    policy_id: str | None
    score: int
    contributions: dict[Signal, int]


@router.post("/risk/assess")
def assess_risk(body: AssessmentRequest, engine: Database) -> RiskAssessment:
    with engine.connect() as conn:
        return evaluate_risk(body.signals, select_policy(conn, body.policy_id))


def select_policy(conn: Connection, requested: str | None) -> PolicyVersion | None:
    policy_id = requested or conn.scalar(
        select(service_metadata.c.value).where(service_metadata.c.key == ACTIVE)
    )
    return read_version(conn, policy_id) if policy_id else None


def evaluate_risk(signals: list[Signal], policy: PolicyVersion | None) -> RiskAssessment:
    contributions = {
        signal: policy.weights.get(signal, 0) if policy else 0
        for signal in sorted(set(signals))
    }
    score = sum(contributions.values())
    return RiskAssessment(
        priority="escalated" if policy and score >= policy.escalation_threshold else "standard",
        policy_id=policy.id if policy else None, score=score, contributions=contributions,
    )
