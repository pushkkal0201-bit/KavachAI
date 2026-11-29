"""Durable human review with opaque references to client-held content."""
from os import getenv
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.engine import Connection, Engine

from authorization import Principal
from storage import decisions, review_resolution_events, reviews

router = APIRouter(prefix="/v1/reviews")
Category = Literal["moderation", "guardrail", "privacy", "appeal"]
Resolution = Literal["approved", "rejected"]


class ReviewSubmission(BaseModel):
    content_ref: UUID
    category: Category


class ReviewRecord(ReviewSubmission):
    id: str
    status: Literal["open", "approved", "rejected"]
    created_at: float
    resolved_at: float | None = None


AuthorizationKind = Literal["tenant_role", "legacy_api_key", "local"]
ReasonCode = Literal["policy_applies", "policy_does_not_apply", "insufficient_evidence", "other"]


class ReviewResolution(BaseModel):
    status: Resolution
    reason_code: ReasonCode | None = None


class ResolutionEvent(BaseModel):
    review_id: str
    decision_id: str | None
    policy_id: str | None
    actor: Principal | None
    authorization: AuthorizationKind
    outcome: Resolution
    reason_code: ReasonCode | None
    occurred_at: float


def resolution_event(conn: Connection, ident: str, principal: Principal | None) -> ResolutionEvent | None:
    tenant = principal.tenant if principal else None
    event = conn.scalar(select(review_resolution_events.c.event).where(
        review_resolution_events.c.review_id == ident, review_resolution_events.c.tenant == tenant,
    ))
    return ResolutionEvent.model_validate(event) if event is not None else None


def get_engine(request: Request) -> Engine:
    storage = getattr(request.app.state, "storage", None)
    if storage is None:
        raise HTTPException(503, "Review store unavailable")
    return storage.engine


Database = Annotated[Engine, Depends(get_engine)]


@router.get("/{ident}/events", response_model=list[ResolutionEvent])
def history(ident: str, request: Request, engine: Database) -> list[ResolutionEvent]:
    principal: Principal | None = getattr(request.state, "principal", None)
    with engine.connect() as conn:
        if conn.scalar(select(reviews.c.id).where(reviews.c.id == ident)) is None:
            raise HTTPException(404, "Review not found")
        event = resolution_event(conn, ident, principal)
    return [event] if event else []


@router.post("", response_model=ReviewRecord, status_code=201)
def submit(body: ReviewSubmission, engine: Database) -> ReviewRecord:
    with engine.begin() as conn:
        return create_review(body, conn)


def create_review(body: ReviewSubmission, conn: Connection) -> ReviewRecord:
    record = ReviewRecord(id=uuid4().hex, status="open", created_at=time(), **body.model_dump())
    conn.execute(reviews.insert().values(**record.model_dump(mode="json")))
    return record


@router.get("", response_model=list[ReviewRecord])
def pending(engine: Database) -> list[ReviewRecord]:
    with engine.connect() as conn:
        rows = conn.execute(select(reviews).where(reviews.c.status == "open").order_by(
            reviews.c.created_at, reviews.c.id,
        ).limit(100)).mappings()
        return [ReviewRecord.model_validate(row) for row in rows]


@router.get("/{ident}", response_model=ReviewRecord)
def read(ident: str, engine: Database) -> ReviewRecord:
    with engine.connect() as conn:
        row = conn.execute(select(reviews).where(reviews.c.id == ident)).mappings().first()
    if row is None:
        raise HTTPException(404, "Review not found")
    return ReviewRecord.model_validate(row)


@router.post("/{ident}/resolve", response_model=ReviewRecord)
def resolve(ident: str, body: ReviewResolution, request: Request, engine: Database) -> ReviewRecord:
    principal: Principal | None = getattr(request.state, "principal", None)
    authorization: AuthorizationKind = "tenant_role" if principal else ("legacy_api_key" if getenv("API_KEY") else "local")
    now = time()
    with engine.begin() as conn:
        changed = conn.execute(update(reviews).where(
            reviews.c.id == ident, reviews.c.status == "open",
        ).values(status=body.status, resolved_at=now))
        row = conn.execute(select(reviews).where(reviews.c.id == ident)).mappings().first()
        if row is None:
            raise HTTPException(404, "Review not found")
        if row.status != body.status:
            raise HTTPException(409, "Review is already resolved")
        record = ReviewRecord.model_validate(row)
        if changed.rowcount == 1:
            passport = conn.scalar(select(decisions.c.record).where(decisions.c.id == record.content_ref.hex))
            if passport is not None and passport.get("review_id") != ident:
                passport = None
            policy = passport.get("policy_snapshot") if passport else None
            event = ResolutionEvent(
                review_id=ident, decision_id=record.content_ref.hex if passport else None,
                policy_id=policy["id"] if policy else None, actor=principal, authorization=authorization,
                outcome=body.status, reason_code=body.reason_code, occurred_at=now,
            )
            conn.execute(review_resolution_events.insert().values(
                review_id=ident, tenant=principal.tenant if principal else None, event=event.model_dump(mode="json"),
            ))
        return record
