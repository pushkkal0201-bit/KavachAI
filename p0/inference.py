import asyncio
from concurrent.futures import ThreadPoolExecutor

from config import Settings
from core import ModerationResult, TextClassifier


class Inference:
    def __init__(self, classifier: TextClassifier, settings: Settings) -> None:
        self.classifier = classifier
        self.timeout = settings.inference_timeout
        self.capacity = settings.inference_workers
        self.active = 0
        self.pool = ThreadPoolExecutor(max_workers=self.capacity)

    async def classify(self, text: str) -> ModerationResult:
        if self.active >= self.capacity:
            return self.classifier.review(text, "Inference capacity unavailable")
        loop = asyncio.get_running_loop()
        self.active += 1
        job = loop.run_in_executor(self.pool, self.classifier.classify, text)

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
