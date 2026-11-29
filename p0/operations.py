"""Live queue, review and local model availability snapshots."""

from collections.abc import Iterator
from time import time

from fastapi import APIRouter, Request
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector
from starlette.datastructures import State
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from reviews import Database
from storage import jobs, reviews

router = APIRouter(prefix="/v1/operations")
KINDS = ("text", "audio", "video")
STATES = ("queued", "running", "failed", "succeeded", "cancelled")


class QueueDepth(BaseModel):
    modality: str
    state: str
    count: int


class OperationSnapshot(BaseModel):
    queue: list[QueueDepth]
    open_reviews: int
    models: dict[str, bool]
    worker_enabled: bool


def read_snapshot(engine: Database, state: State) -> OperationSnapshot:
    with engine.connect() as conn:
        counts = {
            (kind, status): count for kind, status, count in conn.execute(
                select(jobs.c.kind, jobs.c.status, func.count()).where(jobs.c.expires_at > time())
                .group_by(jobs.c.kind, jobs.c.status)
            )
        }
        open_reviews = conn.scalar(select(func.count()).select_from(reviews).where(reviews.c.status == "open")) or 0
    return OperationSnapshot(
        queue=[QueueDepth(modality=kind, state=status, count=counts.get((kind, status), 0))
               for kind in KINDS for status in STATES],
        open_reviews=open_reviews,
        models={
            "text": state.inference.classifier.pipeline is not None,
            "image": state.image_scorer is not None,
            "speech": state.audio_available,
            "video_decoder": state.video_available,
        },
        worker_enabled=state.settings.job_worker,
    )


@router.get("")
def snapshot(request: Request, engine: Database) -> OperationSnapshot:
    return read_snapshot(engine, request.app.state)


class OperationCollector(Collector):
    def __init__(self, state: State) -> None:
        self.state = state

    def describe(self) -> Iterator[GaugeMetricFamily]:
        yield GaugeMetricFamily("kavach_queue_jobs", "Retained jobs by modality and state", labels=["modality", "state"])
        yield GaugeMetricFamily("kavach_open_reviews", "Open human review count")
        yield GaugeMetricFamily("kavach_model_available", "Configured local pipeline availability", labels=["pipeline"])

    def collect(self) -> Iterator[GaugeMetricFamily]:
        storage = getattr(self.state, "storage", None)
        if storage is None:
            return
        try:
            snapshot = read_snapshot(storage.engine, self.state)
        except SQLAlchemyError:
            return
        queue, reviews, models = self.describe()
        for job in snapshot.queue:
            queue.add_metric([job.modality, job.state], job.count)
        reviews.add_metric([], snapshot.open_reviews)
        for label, available in snapshot.models.items():
            models.add_metric([label], int(available))
        yield queue
        yield reviews
        yield models
