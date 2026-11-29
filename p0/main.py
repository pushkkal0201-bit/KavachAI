import json
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel, Field, field_validator
from prometheus_client import Counter, Histogram, make_asgi_app

from advanced import load_local_classifier
from core import TextClassifier

logger = logging.getLogger(__name__)
classifier = TextClassifier()
decisions = Counter("kavach_moderation_decisions_total", "Moderation decisions", ["decision"])
latency = Histogram("kavach_moderation_duration_seconds", "Moderation latency")


@asynccontextmanager
async def lifespan(app):
    global classifier
    classifier = TextClassifier()
    path = os.getenv("KAVACH_MODEL_PATH")
    policy_path = os.getenv("KAVACH_POLICY_PATH")
    if path:
        try:
            policy = None
            if policy_path:
                with open(policy_path, encoding="utf-8") as file:
                    policy = json.load(file)
            classifier = TextClassifier(load_local_classifier(path), policy)
        except Exception:
            logger.warning("Local classifier configuration unavailable; routing to review")
    yield
    classifier = TextClassifier()


app = FastAPI(title="KavachAI", lifespan=lifespan)
app.mount("/metrics", make_asgi_app())


@app.get("/health")
def health():
    return {"status": "ok", "service": "KavachAI"}


@app.get("/v1/status")
def status():
    return {"model_loaded": classifier.pipeline is not None,
            "policy_configured": classifier.policy is not None}


class Request(BaseModel):
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Text must not be blank")
        return value


@app.post("/v1/moderate")
@app.post("/v1/classify")
def moderate(body: Request):
    with latency.time():
        result = classifier.classify(body.text)
    decisions.labels(decision=result["decision"]).inc()
    return result
