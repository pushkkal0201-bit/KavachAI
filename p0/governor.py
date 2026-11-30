"""Tenant budgets and aggregate accounting in each tenant's bound database."""

from dataclasses import dataclass
from threading import Lock
from time import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection, Engine

from authorization import Principal
from identity import event
from reviews import Database
from storage import jobs, resource_governor, webhook_deliveries

router = APIRouter(prefix="/v1/resources")
WINDOW_SECONDS = 60
MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_CONCURRENT_REQUESTS = 32


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    requests_per_minute: int = Field(default=600, ge=1, le=6000)
    concurrent_requests: int = Field(default=16, ge=1, le=MAX_CONCURRENT_REQUESTS)
    pending_jobs: int = Field(default=100, ge=1, le=1000)
    active_jobs: int = Field(default=3, ge=1, le=3)
    media_job_seconds: int = Field(default=180, ge=1, le=180)
    webhook_attempts: int = Field(default=5, ge=1, le=5)
    pending_webhooks: int = Field(default=1000, ge=1, le=10000)
    retained_webhooks: int = Field(default=10000, ge=1, le=100000)
    job_retention_seconds: int = Field(default=86400, ge=60, le=86400)
    inference_concurrency: int = Field(default=8, ge=1, le=8)
    moderation_batch_size: int = Field(default=16, ge=1, le=16)
    evaluation_samples: int = Field(default=32, ge=2, le=32)
    candidate_sample_percent: int = Field(default=100, ge=0, le=100)
    media_body_bytes: int = Field(default=MAX_BODY_BYTES, ge=1024, le=MAX_BODY_BYTES)


def read_budget(conn: Connection) -> Budget:
    return Budget.model_validate(conn.execute(select(resource_governor.c.budget)).scalar_one())


def lock_budget(conn: Connection) -> None:
    conn.execute(update(resource_governor).values(window=resource_governor.c.window))


@dataclass(frozen=True)
class Admission:
    budget: Budget
    denied: str | None
    retry_after: int


class Governor:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.active = 0
        self.lock = Lock()

    def reserve(self) -> int | None:
        with self.lock:
            if self.active >= MAX_CONCURRENT_REQUESTS:
                return None
            self.active += 1
            return self.active

    def admit(self, active: int) -> Admission:
        with self.engine.begin() as conn:
            lock_budget(conn)
            row = conn.execute(select(resource_governor)).one()
            budget = Budget.model_validate(row.budget)
            now = int(time())
            window = now // WINDOW_SECONDS
            accepted = row.accepted if row.window == window else 0
            rejected = row.rejected if row.window == window else 0
            denied = None
            retry = 1
            if accepted >= budget.requests_per_minute:
                denied, retry = "request_rate", WINDOW_SECONDS - now % WINDOW_SECONDS
            elif active > budget.concurrent_requests:
                denied = "request_concurrency"
            values = {"window": window, "accepted": accepted + int(denied is None),
                      "rejected": min(rejected + int(denied is not None), 2_147_483_647)}
            conn.execute(update(resource_governor).values(**values))
            return Admission(budget, denied, retry)

    def budget(self) -> Budget:
        with self.engine.connect() as conn:
            return read_budget(conn)

    def release(self) -> None:
        with self.lock:
            self.active -= 1


class QuotaExhausted(Exception):
    def __init__(self, quota: str) -> None:
        self.quota = quota


class Usage(BaseModel):
    budget: Budget
    window_started_at: int
    accepted_requests: int
    rejected_requests: int
    pending_jobs: int
    active_jobs: int
    active_inference: int
    completed_jobs: int
    failed_jobs: int
    pending_webhooks: int
    retained_webhooks: int


def require_admin(request: Request) -> Principal:
    actor: Principal | None = getattr(request.state, "principal", None)
    if actor is None or actor.role != "administrator" or actor._credential_id is not None:
        raise HTTPException(403, "Named keyfile administrator required")
    if not request.app.state.settings.resource_governor:
        raise HTTPException(404, "Resource governance is disabled")
    return actor


@router.get("/budget")
def usage(request: Request, engine: Database) -> Usage:
    require_admin(request)
    with engine.connect() as conn:
        row = conn.execute(select(resource_governor)).one()
        job_counts = {
            status: count for status, count in conn.execute(select(jobs.c.status, func.count()).where(
                jobs.c.expires_at > time(),
            ).group_by(jobs.c.status))
        }
        delivery_counts: dict[str, int] = dict(conn.execute(select(webhook_deliveries.c.status, func.count()).where(
            webhook_deliveries.c.expires_at > time(),
        ).group_by(webhook_deliveries.c.status)).all())
    window = int(time()) // WINDOW_SECONDS
    return Usage(budget=Budget.model_validate(row.budget), window_started_at=window * WINDOW_SECONDS,
                 accepted_requests=row.accepted if row.window == window else 0,
                 rejected_requests=row.rejected if row.window == window else 0,
                 pending_jobs=job_counts.get("queued", 0), active_jobs=job_counts.get("running", 0),
                 active_inference=request.app.state.inference.active,
                 completed_jobs=job_counts.get("succeeded", 0), failed_jobs=job_counts.get("failed", 0),
                 pending_webhooks=delivery_counts.get("queued", 0) + delivery_counts.get("running", 0),
                 retained_webhooks=sum(delivery_counts.values()))


@router.put("/budget")
def configure_budget(body: Budget, request: Request, engine: Database) -> Budget:
    actor = require_admin(request)
    with engine.begin() as conn:
        conn.execute(update(resource_governor).values(budget=body.model_dump()))
        event(conn, actor, "resource_budget_updated", actor.tenant, budget=body.model_dump())
    return body
