import asyncio
from concurrent.futures import ThreadPoolExecutor

from cache import ModerationCache
from config import Settings
from core import ModerationResult, TextClassifier


class Inference:
    def __init__(self, classifier: TextClassifier, settings: Settings, cache: ModerationCache | None = None) -> None:
        self.classifier = classifier
        self.cache = cache
        self.timeout = settings.inference_timeout
        self.capacity = settings.inference_workers
        self.active = 0
        self.pool = ThreadPoolExecutor(max_workers=self.capacity)

    def run(self, text: str, use_cache: bool) -> ModerationResult:
        if use_cache and self.cache:
            return self.cache.classify(text, self.classifier)
        return self.classifier.classify(text)

    async def classify(self, text: str, *, use_cache: bool = True) -> ModerationResult:
        if self.active >= self.capacity:
            return self.classifier.review(text, "Inference capacity unavailable")
        loop = asyncio.get_running_loop()
        self.active += 1
        job = loop.run_in_executor(self.pool, self.run, text, use_cache)

        def release(finished: asyncio.Future) -> None:
            self.active -= 1
            if not finished.cancelled():
                finished.exception()

        job.add_done_callback(release)
        try:
            return await asyncio.wait_for(asyncio.shield(job), self.timeout)
        except TimeoutError:
            return self.classifier.review(text, "Inference timed out")

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
