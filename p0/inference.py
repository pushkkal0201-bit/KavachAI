import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from prometheus_client import Counter
from sqlalchemy.exc import SQLAlchemyError

from cache import ModerationCache
from typing import TypeVar

from config import Settings
from core import ModerationResult, TextClassifier
from governor import Governor, QuotaExhausted
from text_routing import ContextAssessment, TextRouter

T = TypeVar("T")
INFERENCE_LIMITS = Counter("kavach_inference_limits_total", "Inference limits reached", ["reason"])


class Inference:
    def __init__(self, classifier: TextClassifier, settings: Settings, cache: ModerationCache | None = None,
                 governor: Governor | None = None) -> None:
        self.classifier = classifier
        self.cache = cache
        self.timeout = settings.inference_timeout
        self.capacity = settings.inference_workers
        self.active = 0
        self.governor = governor
        self.pool = ThreadPoolExecutor(max_workers=self.capacity)

    def run(self, text: str, use_cache: bool) -> ModerationResult:
        if use_cache and self.cache:
            return self.cache.classify(text, self.classifier)
        return self.classifier.classify(text)

    async def classify(self, text: str, *, use_cache: bool = True) -> ModerationResult:
        try:
            return await self.dispatch(lambda: self.run(text, use_cache))
        except InferenceUnavailable as exc:
            return self.classifier.review(text, str(exc))

    async def contextual(
        self, router: TextRouter, text: str, context: list[str], *, score_context: bool = False,
    ) -> ContextAssessment:
        try:
            return await self.dispatch(lambda: router.classify(text, context, score_context=score_context))
        except InferenceUnavailable as exc:
            assessment = TextRouter(None, {}).classify(text, context)
            assessment.moderation["reason"] = str(exc)
            return assessment

    async def dispatch(self, run: Callable[[], T]) -> T:
        if self.governor is not None:
            try:
                budget = await asyncio.to_thread(self.governor.budget)
            except SQLAlchemyError:
                raise InferenceUnavailable("Inference budget unavailable") from None
            if self.active >= budget.inference_concurrency:
                INFERENCE_LIMITS.labels("tenant_budget").inc()
                raise QuotaExhausted("inference_concurrency")
        if self.active >= self.capacity:
            INFERENCE_LIMITS.labels("capacity").inc()
            raise InferenceUnavailable("Inference capacity unavailable")
        loop = asyncio.get_running_loop()
        self.active += 1
        job = loop.run_in_executor(self.pool, run)

        def release(finished: asyncio.Future) -> None:
            self.active -= 1
            if not finished.cancelled():
                finished.exception()

        job.add_done_callback(release)
        try:
            return await asyncio.wait_for(asyncio.shield(job), self.timeout)
        except TimeoutError:
            INFERENCE_LIMITS.labels("deadline").inc()
            raise InferenceUnavailable("Inference timed out") from None

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)


class InferenceUnavailable(Exception):
    pass
