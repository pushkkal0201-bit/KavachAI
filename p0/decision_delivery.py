"""Transactional decision notifications with a leased, signed delivery worker."""

import asyncio
import hashlib
import hmac
import json
from dataclasses import dataclass
from time import time
from typing import Literal
from uuid import uuid4

import httpx
from prometheus_client import Counter
from sqlalchemy import delete, func, select, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from governor import QuotaExhausted, read_budget
from storage import decision_idempotency, service_metadata, webhook_deliveries

MAX_ATTEMPTS = 5
RETENTION = 86400
LEASE = 15
DeliveryStatus = Literal["sent", "retry", "failed"]
DELIVERIES = Counter("kavach_decision_webhook_deliveries_total", "Webhook delivery outcomes", ["status"])


def serialize(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()


def lock_delivery(conn: Connection) -> None:
    conn.execute(update(service_metadata).where(
        service_metadata.c.key == "decision_delivery_lock",
    ).values(value="1"))


def enqueue(conn: Connection, url: str, decision_id: str, review_id: str, occurred: float,
            *, governed: bool = False) -> None:
    if governed:
        # All governed producers serialize on the existing outbox lock. Count
        # retained rows as well as pending deliveries so a fast receiver cannot
        # bypass the retained-record budget. Expired rows are purged under lock.
        lock_delivery(conn)
        now = time()
        conn.execute(delete(webhook_deliveries).where(webhook_deliveries.c.expires_at <= now))
        budget = read_budget(conn)
        counts: dict[str, int] = dict(conn.execute(select(webhook_deliveries.c.status, func.count())
                                   .group_by(webhook_deliveries.c.status)).all())
        if counts.get("queued", 0) + counts.get("running", 0) >= budget.pending_webhooks:
            raise QuotaExhausted("webhook_capacity")
        if sum(counts.values()) >= budget.retained_webhooks:
            raise QuotaExhausted("webhook_retention")
    event = uuid4().hex
    conn.execute(webhook_deliveries.insert().values(
        id=event, destination=hashlib.sha256(url.encode()).hexdigest(),
        payload={
            "event_id": event, "type": "moderation.decision.created", "decision_id": decision_id,
            "review_id": review_id, "occurred_at": occurred,
        },
        status="queued", attempts=0, available_at=occurred, expires_at=occurred + RETENTION,
    ))


@dataclass(frozen=True)
class Lease:
    event: str
    token: str
    attempts: int
    payload: dict


def claim(engine: Engine, destination: str, *, governed: bool = False) -> Lease | None:
    now = time()
    with engine.begin() as conn:
        lock_delivery(conn)
        row = conn.execute(select(
            webhook_deliveries.c.id, webhook_deliveries.c.payload, webhook_deliveries.c.attempts,
        ).where(
            webhook_deliveries.c.status.in_(("queued", "running")),
            webhook_deliveries.c.available_at <= now, webhook_deliveries.c.expires_at > now,
            webhook_deliveries.c.destination == destination,
        ).order_by(webhook_deliveries.c.available_at, webhook_deliveries.c.id).limit(1)).first()
        if row is None:
            return None
        attempts = read_budget(conn).webhook_attempts if governed else MAX_ATTEMPTS
        if row.attempts >= attempts:
            conn.execute(update(webhook_deliveries).where(webhook_deliveries.c.id == row.id)
                         .values(status="failed", lease_token=None))
            return None
        lease = Lease(event=row.id, token=uuid4().hex, attempts=row.attempts + 1, payload=row.payload)
        conn.execute(update(webhook_deliveries).where(webhook_deliveries.c.id == row.id).values(
            status="running", available_at=now + LEASE, attempts=lease.attempts, lease_token=lease.token,
        ))
        return lease


def finish(engine: Engine, lease: Lease, result: DeliveryStatus, *, governed: bool = False) -> None:
    now = time()
    with engine.begin() as conn:
        attempts = read_budget(conn).webhook_attempts if governed else MAX_ATTEMPTS
        status = "queued" if result == "retry" and lease.attempts < attempts else (
            "sent" if result == "sent" else "failed"
        )
        updated = conn.execute(update(webhook_deliveries).where(
            webhook_deliveries.c.id == lease.event, webhook_deliveries.c.lease_token == lease.token,
            webhook_deliveries.c.available_at > now,
        ).values(status=status, available_at=now + 2 ** lease.attempts, lease_token=None))
    if updated.rowcount == 1:
        DELIVERIES.labels(status).inc()


async def deliver(client: httpx.AsyncClient, url: str, secret: bytes, lease: Lease) -> DeliveryStatus:
    payload = serialize(lease.payload)
    timestamp = str(int(time()))
    digest = hmac.digest(secret, timestamp.encode() + b"." + lease.event.encode() + b"." + payload, "sha256")
    headers = {
        "Content-Type": "application/json", "X-Kavach-Event": lease.event,
        "X-Kavach-Timestamp": timestamp, "X-Kavach-Signature": f"sha256={digest.hex()}",
    }
    try:
        async with asyncio.timeout(5):
            async with client.stream("POST", url, headers=headers, content=payload) as response:
                if response.is_success:
                    return "sent"
                if response.status_code in {408, 429} or response.is_server_error:
                    return "retry"
                return "failed"
    except (httpx.HTTPError, TimeoutError):
        return "retry"


def purge(engine: Engine) -> None:
    now = time()
    with engine.begin() as conn:
        conn.execute(delete(decision_idempotency).where(decision_idempotency.c.expires_at <= now))
        conn.execute(delete(webhook_deliveries).where(webhook_deliveries.c.expires_at <= now))


async def run_delivery_worker(engine: Engine, stop: asyncio.Event, url: str | None, secret: bytes,
                              *, governed: bool = False) -> None:
    destination = hashlib.sha256(url.encode()).hexdigest() if url else None
    next_purge = 0.0
    async with httpx.AsyncClient(timeout=4, trust_env=False, follow_redirects=False) as client:
        while not stop.is_set():
            try:
                if time() >= next_purge:
                    await asyncio.to_thread(purge, engine)
                    next_purge = time() + 60
                if url and destination:
                    lease = await asyncio.to_thread(claim, engine, destination, governed=governed)
                    if lease:
                        result = await deliver(client, url, secret, lease)
                        await asyncio.to_thread(finish, engine, lease, result, governed=governed)
                        continue
            except SQLAlchemyError:
                DELIVERIES.labels("database_error").inc()
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.5 if destination else 60)
            except TimeoutError:
                pass
