"""Bounded durable moderation jobs with lease fencing and limited retention."""
import asyncio
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal, TypeVar
from uuid import uuid4

from prometheus_client import Counter
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from authorization import AuthPolicy, Principal
from config import Settings
from core import ModerationResult
from governor import read_budget
from identity import lookup_managed
from inference import Inference
from storage import jobs, service_metadata


JobKind = Literal["text", "audio", "video"]
Result = TypeVar("Result")

JOB_EVENTS = Counter("kavach_job_events_total", "Moderation queue events", ["outcome"])


class QueueFull(Exception):
    pass


class JobConflict(Exception):
    pass


@dataclass(frozen=True)
class Claim:
    id: str
    token: str
    text: str
    attempts: int
    kind: JobKind = "text"
    issuer: str | None = None
    process_seconds: int | None = None


class JobQueue:
    def __init__(self, engine: Engine, settings: Settings, policy: AuthPolicy | None = None) -> None:
        self.engine = engine
        self.policy = policy if settings.managed_identity else None
        self.capacity = settings.job_capacity
        self.governed = settings.resource_governor
        self.max_attempts = settings.job_attempts
        self.retention = settings.job_retention
        self.lease = settings.inference_timeout + 15
        self.audio_capacity = settings.audio_job_capacity
        self.leases = {"text": self.lease, "audio": settings.audio_timeout + 15,
                       "video": settings.video_timeout + 15}

    @contextmanager
    def write(self) -> Iterator[Connection]:
        with self.engine.begin() as conn:
            # A portable write lock serializes admission and claims across processes.
            conn.execute(update(service_metadata).where(
                service_metadata.c.key == "job_queue_lock"
            ).values(value="1"))
            yield conn

    def maintain(self, conn: Connection, now: float) -> None:
        conn.execute(delete(jobs).where(jobs.c.expires_at <= now))
        conn.execute(update(jobs).where(
            jobs.c.status == "running", jobs.c.lease_until <= now,
            jobs.c.attempts >= self.max_attempts,
        ).values(status="failed", lease_token=None, lease_until=None))
        conn.execute(update(jobs).where(
            jobs.c.status == "running", jobs.c.lease_until <= now,
        ).values(status="queued", available_at=now, lease_token=None, lease_until=None))

    def check_capacity(self, conn: Connection, kind: JobKind, *, retry: bool = False) -> None:
        count = conn.scalar(select(func.count()).select_from(jobs).where(
            jobs.c.status.in_(("queued", "running"))
        ))
        if self.governed:
            pending = conn.scalar(select(func.count()).select_from(jobs).where(jobs.c.status == "queued")) or 0
            if pending >= read_budget(conn).pending_jobs:
                JOB_EVENTS.labels("full").inc()
                raise QueueFull
        media_count = 0
        if kind != "text" and not retry:
            media_count = conn.scalar(select(func.count()).select_from(jobs).where(
                jobs.c.kind.in_(("audio", "video")), jobs.c.status.in_(("queued", "running", "failed")),
            )) or 0
        if (count is not None and count >= self.capacity) or media_count >= self.audio_capacity:
            JOB_EVENTS.labels("full").inc()
            raise QueueFull

    def submit(self, content: str, kind: JobKind = "text", *, actor: Principal | None = None) -> str:
        ident = uuid4().hex
        with self.write() as conn:
            now = time.time()
            self.maintain(conn, now)
            self.check_capacity(conn, kind)
            retention = self.retention
            if self.governed:
                retention = min(retention, read_budget(conn).job_retention_seconds)
            conn.execute(jobs.insert().values(
                id=ident, kind=kind, status="queued", payload=content, attempts=0,
                issuer_credential_id=actor._credential_id if actor is not None else None,
                available_at=now, expires_at=now + retention,
            ))
        JOB_EVENTS.labels("submitted").inc()
        return ident

    def status(self, ident: str, kind: JobKind = "text") -> dict[str, object] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(
                jobs.c.id, jobs.c.status, jobs.c.result, jobs.c.attempts,
            ).where(jobs.c.id == ident, jobs.c.kind == kind, jobs.c.expires_at > time.time())).mappings().first()
        return dict(row) if row else None

    def change(self, ident: str, action: str, kind: JobKind = "text") -> bool:
        with self.write() as conn:
            now = time.time()
            self.maintain(conn, now)
            status = conn.scalar(select(jobs.c.status).where(jobs.c.id == ident, jobs.c.kind == kind))
            if status is None:
                return False
            values: dict[str, object]
            if action == "cancel":
                if status == "cancelled":
                    return True
                if status not in {"queued", "running", "failed"}:
                    raise JobConflict
                values = {"status": "cancelled", "payload": None, "lease_token": None, "lease_until": None}
            else:
                if status != "failed":
                    raise JobConflict
                self.check_capacity(conn, kind, retry=True)
                values = {"status": "queued", "attempts": 0, "available_at": now}
            conn.execute(update(jobs).where(jobs.c.id == ident).values(**values))
        return True

    def issuer_allowed(self, conn: Connection, claim: Claim) -> bool:
        if claim.issuer is None:
            return True
        if self.policy is None:
            return False
        actor = lookup_managed(conn, self.policy, credential_id=claim.issuer)
        path = "/v1/jobs" if claim.kind == "text" else f"/v1/media/{claim.kind}/jobs"
        return actor is not None and actor.allows("POST", path)

    def cancel_unauthed(self, conn: Connection, ident: str) -> None:
        conn.execute(update(jobs).where(jobs.c.id == ident).values(
            status="cancelled", payload=None, lease_token=None, lease_until=None,
        ))
        JOB_EVENTS.labels("issuer_denied").inc()

    def claim(self, kind: JobKind = "text") -> Claim | None:
        with self.write() as conn:
            now = time.time()
            self.maintain(conn, now)
            budget = read_budget(conn) if self.governed else None
            if budget is not None:
                active = conn.scalar(select(func.count()).select_from(jobs).where(jobs.c.status == "running")) or 0
                if active >= budget.active_jobs:
                    return None
            row = conn.execute(select(jobs.c.id, jobs.c.payload, jobs.c.attempts, jobs.c.issuer_credential_id).where(
                jobs.c.kind == kind, jobs.c.status == "queued", jobs.c.available_at <= now,
            ).order_by(jobs.c.available_at, jobs.c.id).limit(1)).first()
            if row is None:
                return None
            limit = budget.media_job_seconds if budget is not None and kind != "text" else None
            claim = Claim(row.id, uuid4().hex, row.payload, row.attempts + 1, kind, row.issuer_credential_id, limit)
            if not self.issuer_allowed(conn, claim):
                self.cancel_unauthed(conn, claim.id)
                return None
            conn.execute(update(jobs).where(jobs.c.id == claim.id).values(
                status="running", attempts=claim.attempts, lease_token=claim.token,
                lease_until=now + (min(self.leases[kind], limit + 15) if limit is not None else self.leases[kind]),
            ))
            return claim

    def active(self, claim: Claim) -> bool:
        now = time.time()
        with self.engine.connect() as conn:
            return self.issuer_allowed(conn, claim) and conn.scalar(select(jobs.c.id).where(
                jobs.c.id == claim.id, jobs.c.lease_token == claim.token,
                jobs.c.lease_until > now, jobs.c.expires_at > now,
            )) is not None

    def finish(self, claim: Claim, result: object | None) -> None:
        with self.write() as conn:
            now = time.time()
            if not self.issuer_allowed(conn, claim):
                has_lease = conn.scalar(select(jobs.c.id).where(jobs.c.id == claim.id, jobs.c.lease_token == claim.token))
                if has_lease:
                    self.cancel_unauthed(conn, claim.id)
                return
            if result is not None:
                values = dict(status="succeeded", result=result, payload=None)
            elif claim.attempts >= self.max_attempts:
                values = dict(status="failed")
            else:
                values = dict(status="queued", available_at=now + min(2 ** (claim.attempts - 1), 60))
            conn.execute(update(jobs).where(
                jobs.c.id == claim.id, jobs.c.lease_token == claim.token,
                jobs.c.lease_until > now, jobs.c.expires_at > now,
            ).values(lease_token=None, lease_until=None, **values))


async def run_worker(queue: JobQueue, inference: Inference, stop: asyncio.Event) -> None:
    async def classify(claim: Claim) -> ModerationResult | None:
        result = await inference.classify(claim.text, use_cache=False)
        if result["reason"] in {
            "Inference capacity unavailable", "Inference timed out", "Inference or policy unavailable",
        }:
            return None
        return result

    await process_queue(queue, stop, "text", classify)


async def process_queue(
    queue: JobQueue, stop: asyncio.Event, kind: JobKind, process: Callable[[Claim], Awaitable[Result | None]],
) -> None:
    while not stop.is_set():
        try:
            claim = await asyncio.to_thread(queue.claim, kind)
            if claim:
                try:
                    async with asyncio.timeout(claim.process_seconds):
                        result = await process(claim)
                except Exception:
                    result = None
                await asyncio.to_thread(queue.finish, claim, result)
                continue
        except SQLAlchemyError:
            JOB_EVENTS.labels("database_error").inc()
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.25)
        except TimeoutError:
            pass
