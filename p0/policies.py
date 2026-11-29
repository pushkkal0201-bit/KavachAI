"""Immutable review policies and reproducible advisory risk decisions."""
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from guardrails import Signal
from reviews import Database
from storage import policies, service_metadata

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
def create_policy(body: PolicySpec, engine: Database) -> PolicyVersion:
    ident, created_at = uuid4().hex, time()
    with engine.begin() as conn:
        conn.execute(policies.insert().values(id=ident, spec=body.model_dump(), created_at=created_at))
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


@router.put("/policies/{policy_id}/activate")
def activate_policy(policy_id: PolicyId, engine: Database) -> PolicyVersion:
    with engine.begin() as conn:
        policy = read_version(conn, policy_id)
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
