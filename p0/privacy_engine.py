"""Configurable privacy inspection and expiring summary reports."""

import asyncio
import hashlib
import hmac
from collections import Counter
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from config import Settings
from inference import Inference
from privacy_detection import Category, Entity, Recognizer, builtin, non_overlapping
from reviews import Database
from storage import privacy_reports

router = APIRouter(prefix="/v1/privacy")
CATEGORIES: set[Category] = {
    "email", "phone", "ip_address", "payment_card", "iban", "person", "address", "credential",
}
RecognizedCoverage = Literal["disabled", "spacy", "presidio", "unavailable"]
PrivacyId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class PrivacyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4096)
    categories: set[Category] = Field(default_factory=lambda: set(CATEGORIES), min_length=1)
    mode: Literal["redact", "mask", "pseudonymize"] = "redact"
    mask_character: Literal["*", "#", "•"] = "*"
    retain_summary: bool = False


class PrivacySummary(BaseModel):
    counts: dict[Category, int]
    ner_coverage: RecognizedCoverage
    id: PrivacyId | None = None
    expires_at: float | None = None


class PrivacyInspection(BaseModel):
    text: str
    entities: list[Entity]
    report: PrivacySummary


async def inspect_entities(text: str, categories: set[Category], request: Request) -> tuple[list[Entity], RecognizedCoverage]:
    settings: Settings = request.app.state.settings
    recognizer: Recognizer | None = request.app.state.privacy_recognizer
    inference: Inference = request.app.state.inference
    candidates = builtin(text)
    coverage: RecognizedCoverage = "disabled"
    if "person" in categories and settings.privacy_ner_path:
        coverage = "unavailable"
        if recognizer:
            try:
                candidates.extend(await inference.dispatch(lambda: recognizer(text)))
                coverage = settings.privacy_ner_provider
            except Exception:
                pass
    return non_overlapping(candidates, len(text), categories), coverage


def transform(body: PrivacyRequest, entities: list[Entity], secret: str) -> str:
    parts = []
    previous = 0
    for entity in entities:
        parts.append(body.text[previous:entity.start])
        category = entity.category.upper()
        if body.mode == "mask":
            parts.append(body.mask_character * (entity.end - entity.start))
        elif body.mode == "pseudonymize":
            value = body.text[entity.start:entity.end]
            digest = hmac.new(secret.encode(), f"{category}\x00{value}".encode(), hashlib.sha256)
            parts.append(f"[{category}_{digest.hexdigest()[:24]}]")
        else:
            parts.append(f"[{category}]")
        previous = entity.end
    parts.append(body.text[previous:])
    return "".join(parts)


def persist_report(engine: Engine, report: PrivacySummary, retention: int) -> PrivacySummary:
    ident, expires_at = uuid4().hex, time() + retention
    report = report.model_copy(update={"id": ident, "expires_at": expires_at})
    with engine.begin() as conn:
        conn.execute(privacy_reports.insert().values(
            id=ident, expires_at=expires_at, report=report.model_dump(mode="json"),
        ))
    return report


@router.post("/inspect")
async def inspect_privacy(body: PrivacyRequest, request: Request, engine: Database) -> PrivacyInspection:
    settings: Settings = request.app.state.settings
    key = settings.privacy_pseudonym_key
    if body.mode == "pseudonymize" and key is None:
        raise HTTPException(503, "Pseudonymization unavailable")
    entities, coverage = await inspect_entities(body.text, body.categories, request)
    report = PrivacySummary(counts=dict(Counter(entity.category for entity in entities)), ner_coverage=coverage)
    if body.retain_summary:
        report = await asyncio.to_thread(persist_report, engine, report, settings.privacy_retention)
    return PrivacyInspection(
        text=transform(body, entities, key.get_secret_value() if key else ""), entities=entities, report=report,
    )


class PrivacyReportPage(BaseModel):
    items: list[PrivacySummary]
    next_cursor: PrivacyId | None
    retention_seconds: int


@router.get("/reports", response_model=PrivacyReportPage)
def list_reports(
    request: Request, engine: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: PrivacyId | None = None,
) -> PrivacyReportPage:
    query = select(privacy_reports.c.id, privacy_reports.c.report).where(
        privacy_reports.c.expires_at > time(),
    )
    if cursor is not None:
        query = query.where(privacy_reports.c.id > cursor)
    with engine.connect() as conn:
        rows = conn.execute(query.order_by(privacy_reports.c.id).limit(limit + 1)).all()
    return PrivacyReportPage(
        items=[PrivacySummary.model_validate(row.report) for row in rows[:limit]],
        next_cursor=rows[limit - 1].id if len(rows) > limit else None,
        retention_seconds=request.app.state.settings.privacy_retention,
    )


@router.get("/reports/{ident}")
def get_report(ident: PrivacyId, engine: Database) -> PrivacySummary:
    with engine.connect() as conn:
        row = conn.scalar(select(privacy_reports.c.report).where(
            privacy_reports.c.id == ident, privacy_reports.c.expires_at > time(),
        ))
    if row is None:
        raise HTTPException(404, "Privacy report not found")
    return PrivacySummary.model_validate(row)


@router.delete("/reports/{ident}", status_code=204, response_class=Response)
def remove_report(ident: PrivacyId, engine: Database) -> Response:
    with engine.begin() as conn:
        conn.execute(delete(privacy_reports).where(privacy_reports.c.id == ident))
    return Response(status_code=204)


def purge_expired(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(delete(privacy_reports).where(privacy_reports.c.expires_at <= time()))


async def expire_reports(engine: Engine, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.to_thread(purge_expired, engine)
        except SQLAlchemyError:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            pass
