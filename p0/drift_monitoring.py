"""Opt-in persistent Evidently monitoring for bounded numeric windows."""

import asyncio
from time import time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Engine

from drift_audit import prediction_drift
from inference import Inference, InferenceUnavailable
from reviews import Database
from storage import drift_references, drift_reports, service_metadata

router = APIRouter(prefix="/v1/drift")
ReferenceId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]
Number = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Window = Annotated[list[Number], Field(min_length=100, max_length=5000)]
MAX_REFERENCES = 100
MAX_REPORTS_PER_REFERENCE = 500
DRIFT_REPORTS = Counter("kavach_drift_reports_total", "Observed numeric distribution comparisons", ["status"])
DRIFT_REPORTS.labels("shift")
DRIFT_REPORTS.labels("no_detected_shift")


class SampleWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_revision: Label
    sampling_protocol: Label
    prediction: Window
    features: dict[Label, Window] = Field(default_factory=dict, max_length=4)

    @model_validator(mode="after")
    def equal_row_counts(self) -> "SampleWindow":
        if any(len(feature) != len(self.prediction) for feature in self.features.values()):
            raise ValueError("Numeric features must match the score count")
        return self


class ReferenceWindow(SampleWindow):
    threshold: float = Field(default=0.05, strict=True, gt=0, le=10, allow_inf_nan=False)


class ReferenceSummary(BaseModel):
    id: ReferenceId
    created_at: float
    model_revision: str
    sampling_protocol: str
    rows: int
    features: list[str]
    threshold: float


class DriftReport(BaseModel):
    id: ReferenceId
    reference_id: ReferenceId
    created_at: float
    model_revision: str
    results: dict[str, dict]
    distribution_shift_detected: bool


def summary(ident: str, created: float, data: ReferenceWindow) -> ReferenceSummary:
    return ReferenceSummary(
        id=ident, created_at=created, model_revision=data.model_revision, sampling_protocol=data.sampling_protocol,
        rows=len(data.prediction), features=sorted(data.features), threshold=data.threshold,
    )


def enabled(request: Request) -> None:
    if not request.app.state.settings.drift_monitoring:
        raise HTTPException(503, "Drift monitoring is disabled")


@router.post("/references", status_code=201)
def register_reference(body: ReferenceWindow, request: Request, engine: Database) -> ReferenceSummary:
    enabled(request)
    ident, created = uuid4().hex, time()
    with engine.begin() as conn:
        conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))
        count = conn.scalar(select(func.count()).select_from(drift_references)) or 0
        if count >= MAX_REFERENCES:
            raise HTTPException(409, "Reference window capacity reached")
        conn.execute(drift_references.insert().values(
            id=ident, created_at=created, window=body.model_dump(mode="json"),
        ))
    return summary(ident, created, body)


@router.get("/references")
def list_references(engine: Database) -> list[ReferenceSummary]:
    with engine.connect() as conn:
        rows = conn.execute(select(drift_references).order_by(
            drift_references.c.created_at.desc(), drift_references.c.id.desc(),
        ))
        return [summary(row.id, row.created_at, ReferenceWindow.model_validate(row.window)) for row in rows]


def get_reference(engine: Engine, ident: str) -> ReferenceWindow:
    with engine.connect() as conn:
        record = conn.scalar(select(drift_references.c.window).where(drift_references.c.id == ident))
    if record is None:
        raise HTTPException(404, "Reference window not found")
    return ReferenceWindow.model_validate(record)


def compare(reference: ReferenceWindow, current: SampleWindow) -> dict[str, dict]:
    channels = [("prediction", reference.prediction, current.prediction)]
    channels.extend((f"feature.{key}", reference.features[key], current.features[key])
                    for key in sorted(reference.features))
    return {channel: prediction_drift(left, right, threshold=reference.threshold)
            for channel, left, right in channels}


def save_report(engine: Engine, report: DriftReport) -> None:
    ident = report.reference_id
    with engine.begin() as conn:
        conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))
        conn.execute(drift_reports.insert().values(
            id=report.id, reference_id=ident, created_at=report.created_at, report=report.model_dump(mode="json"),
        ))
        old = select(drift_reports.c.id).where(drift_reports.c.reference_id == ident).order_by(
            drift_reports.c.created_at.desc(), drift_reports.c.id.desc(),
        ).offset(MAX_REPORTS_PER_REFERENCE)
        conn.execute(delete(drift_reports).where(drift_reports.c.id.in_(old)))


@router.post("/references/{ident}/compare", status_code=201)
async def compare_window(ident: ReferenceId, body: SampleWindow, request: Request, engine: Database) -> DriftReport:
    enabled(request)
    reference = await asyncio.to_thread(get_reference, engine, ident)
    if (
        reference.model_revision != body.model_revision or reference.sampling_protocol != body.sampling_protocol
        or reference.features.keys() != body.features.keys()
    ):
        raise HTTPException(409, "Window provenance or feature schema differs from reference")
    inference: Inference = request.app.state.inference
    try:
        results = await inference.dispatch(lambda: compare(reference, body))
    except (ImportError, InferenceUnavailable, ValueError):
        raise HTTPException(503, "Drift calculation unavailable") from None
    shifted = any(result["status"] == "drift_detected" for result in results.values())
    report = DriftReport(
        id=uuid4().hex, reference_id=ident, created_at=time(), model_revision=reference.model_revision,
        results=results, distribution_shift_detected=shifted,
    )
    await asyncio.to_thread(save_report, engine, report)
    DRIFT_REPORTS.labels("shift" if shifted else "no_detected_shift").inc()
    return report


@router.get("/reports")
def list_reports(engine: Database, reference_id: ReferenceId | None = None) -> list[DriftReport]:
    query = select(drift_reports.c.report)
    if reference_id is not None:
        query = query.where(drift_reports.c.reference_id == reference_id)
    with engine.connect() as conn:
        records = conn.scalars(query.order_by(drift_reports.c.created_at.desc(), drift_reports.c.id.desc()).limit(25))
        return [DriftReport.model_validate(record) for record in records]
