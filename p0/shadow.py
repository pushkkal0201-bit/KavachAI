"""Optional bounded ONNX shadow worker with aggregate-only retention."""

import asyncio
import hmac
from pathlib import Path
from time import perf_counter, time
from typing import Literal

from fastapi import APIRouter, Request
from prometheus_client import Counter
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.engine import Engine

from advanced import load_onnx_classifier
from artifacts import AuditKey, verify_file
from config import Settings
from core import TextClassifier
from deployment_guardian import AUTO_PAUSES, Deployment, record_observation, sampling_config
from inference import Inference, InferenceUnavailable
from model_lifecycle import actor, load_version, lock
from reviews import Database
from storage import shadow_metrics

router = APIRouter(prefix="/v1/model-lifecycle")
OUTCOMES = Counter("kavach_shadow_outcomes_total", "Advisory shadow sample outcomes", ["outcome"])
Outcome = Literal["scored", "inconclusive", "failed"]
RETENTION_HOURS = 168


class ShadowWindow(BaseModel):
    candidate: str
    primary: str
    hour: int
    scored: int
    disagreed: int
    inconclusive: int
    failed: int
    elapsed_seconds: float


class ShadowRunner:
    def __init__(
        self, engine: Engine, inference: Inference, settings: Settings,
        candidate: str, primary: str, secret: bytes,
    ) -> None:
        self.engine = engine
        self.inference = inference
        self.candidate = candidate
        self.primary = primary
        self.secret = secret
        self.sample_percent = settings.shadow_sample_percent
        self.audit_key = settings.audit_key.get_secret_value().encode() if settings.audit_key else None
        self.gap = settings.shadow_disagreement_gap
        self.task: asyncio.Task[None] | None = None

    def observe(self, text: str, primary_scores: dict[str, float], *, sample_cap: int = 100) -> None:
        if not primary_scores:
            return
        if self.inference.active or (self.task is not None and not self.task.done()):
            OUTCOMES.labels("busy").inc()
            return
        self.task = asyncio.create_task(self.measure(text, primary_scores.copy(), sample_cap=sample_cap))

    def eligibility(self) -> tuple[dict[str, str], Deployment | None, int] | None:
        with self.engine.connect() as conn:
            managed, deployment = sampling_config(conn, self.primary, self.candidate, self.audit_key)
            if managed and deployment is None:
                return None
            version = load_version(conn, self.candidate)
            if version.status != "advisory_approved":
                return None
        percent = self.sample_percent
        if deployment is not None:
            percent = (deployment.config.shadow_percent if deployment.stage is None
                       else deployment.config.stages[deployment.stage])
        return version.card.labels, deployment, percent

    async def measure(self, text: str, primary_scores: dict[str, float], *, sample_cap: int = 100) -> None:
        started = perf_counter()
        try:
            selected = await asyncio.to_thread(self.eligibility)
            if selected is None:
                OUTCOMES.labels("ineligible").inc()
                return
            labels, deployment, percent = selected
            sample = hmac.digest(self.secret, text.encode("utf-8", errors="surrogatepass"), "sha256")
            if int.from_bytes(sample[:8], "big") >= (2 ** 64 * min(percent, sample_cap) // 100):
                return
            outcome: Outcome = "failed"
            disagreed = False
            try:
                response = await self.inference.dispatch(lambda: self.inference.run(text, use_cache=False))
                scores = {labels[name]: value for name, value in response["scores"].items() if name in labels}
                shared = scores.keys() & primary_scores.keys()
                if response["scores"]:
                    outcome = "scored" if shared else "inconclusive"
                    disagreed = any(abs(primary_scores[name] - scores[name]) >= self.gap for name in shared)
            except InferenceUnavailable:
                pass
            await asyncio.to_thread(self.save, outcome, disagreed, perf_counter() - started, deployment)
            OUTCOMES.labels(outcome).inc()
        except Exception:
            OUTCOMES.labels("unavailable").inc()

    def save(self, outcome: Outcome, disagreed: bool, elapsed: float, deployment: Deployment | None = None) -> None:
        hour = int(time()) // 3600
        identity = {"candidate": self.candidate, "primary": self.primary, "hour": hour}
        row = (
            (shadow_metrics.c.candidate == self.candidate)
            & (shadow_metrics.c.primary == self.primary)
            & (shadow_metrics.c.hour == hour)
        )
        counter = shadow_metrics.c[outcome]
        auto_paused = False
        with self.engine.begin() as conn:
            lock(conn)
            if deployment is not None and self.audit_key is not None:
                auto_paused = record_observation(conn, deployment, outcome, disagreed, elapsed, self.audit_key)
            removed_before = hour - RETENTION_HOURS + 1
            conn.execute(delete(shadow_metrics).where(shadow_metrics.c.hour < removed_before))
            modified = conn.execute(update(shadow_metrics).where(row).values({
                outcome: counter + 1,
                "disagreed": shadow_metrics.c.disagreed + int(disagreed),
                "elapsed_seconds": shadow_metrics.c.elapsed_seconds + elapsed,
            }))
            if modified.rowcount == 0:
                conn.execute(shadow_metrics.insert().values(
                    **identity, scored=int(outcome == "scored"), failed=int(outcome == "failed"),
                    inconclusive=int(outcome == "inconclusive"), disagreed=int(disagreed), elapsed_seconds=elapsed,
                ))

        if auto_paused:
            AUTO_PAUSES.inc()

    async def close(self) -> None:
        try:
            if self.task is not None:
                await self.task
        finally:
            self.inference.close()


def prepare_shadow(engine: Engine, settings: Settings) -> ShadowRunner | None:
    candidate, primary = settings.shadow_candidate_sha256, settings.model_sha256
    config, secret, root = settings.shadow_tokenizer_directory, settings.shadow_sampling_key, settings.model_artifact_directory
    if not (candidate and primary and candidate != primary and config and secret and root):
        return None
    secret_bytes = secret.get_secret_value().encode()
    if len(secret_bytes) < 32:
        OUTCOMES.labels("configuration_unavailable").inc()
        return None
    try:
        with engine.connect() as conn:
            version = load_version(conn, candidate)
        if (
            version.status != "advisory_approved" or version.card.runtime != "onnxruntime"
            or version.card.device != "cpu" or len(set(version.card.labels.values())) != len(version.card.labels)
        ):
            return None
        graph = Path(root) / f"{candidate}.onnx"
        if graph.is_symlink() or not graph.is_file() or not 0 < graph.stat().st_size <= 2 * 1024**3:
            return None
        if not verify_file(graph, candidate):
            return None
        classifier = TextClassifier(load_onnx_classifier(config, str(graph), "sigmoid"), advisory=True)
    except Exception:
        OUTCOMES.labels("configuration_unavailable").inc()
        return None
    limits = settings.model_copy(update={"inference_workers": 1, "inference_timeout": settings.shadow_timeout})
    return ShadowRunner(engine, Inference(classifier, limits), settings, candidate, primary, secret_bytes)


@router.get("/shadow")
def list_shadow(request: Request, engine: Database, key: AuditKey) -> list[ShadowWindow]:
    actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        rows = conn.execute(select(shadow_metrics).where(
            shadow_metrics.c.hour > int(time()) // 3600 - RETENTION_HOURS,
        ).order_by(shadow_metrics.c.hour.desc(), shadow_metrics.c.candidate, shadow_metrics.c.primary).limit(100))
        return [ShadowWindow.model_validate(row._mapping) for row in rows]
