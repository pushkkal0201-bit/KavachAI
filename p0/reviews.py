"""Durable human review with opaque references to client-held content."""
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.engine import Connection, Engine

from storage import reviews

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


class ReviewResolution(BaseModel):
    status: Resolution


def get_engine(request: Request) -> Engine:
    storage = getattr(request.app.state, "storage", None)
    if storage is None:
        raise HTTPException(503, "Review store unavailable")
    return storage.engine


Database = Annotated[Engine, Depends(get_engine)]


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
def resolve(ident: str, body: ReviewResolution, engine: Database) -> ReviewRecord:
    with engine.begin() as conn:
        conn.execute(update(reviews).where(
            reviews.c.id == ident, reviews.c.status == "open",
        ).values(status=body.status, resolved_at=time()))
        row = conn.execute(select(reviews).where(reviews.c.id == ident)).mappings().first()
        if row is None:
            raise HTTPException(404, "Review not found")
        if row.status != body.status:
            raise HTTPException(409, "Review is already resolved")
        return ReviewRecord.model_validate(row)
