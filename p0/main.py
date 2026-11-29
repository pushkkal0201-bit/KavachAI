import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram, make_asgi_app
from pydantic import BaseModel, Field, field_validator

from advanced import load_local_classifier
from config import Settings, log_event
from core import ModerationResult, TextClassifier
from inference import Inference
from runtime import configure_runtime
from storage import Storage

logger = logging.getLogger(__name__)
decisions = Counter("kavach_moderation_decisions_total", "Moderation decisions", ["decision"])
latency = Histogram("kavach_moderation_duration_seconds", "Moderation latency")


def load_classifier(settings: Settings) -> TextClassifier:
    if settings.model_path:
        try:
            policy = None
            if settings.policy_path:
                with open(settings.policy_path, encoding="utf-8") as file:
                    policy = json.load(file)
            return TextClassifier(load_local_classifier(settings.model_path, settings.model_device), policy)
        except Exception:
            log_event(logger, logging.WARNING, "classifier_configuration_unavailable")
    return TextClassifier()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    logger.setLevel(settings.log_level)
    storage = Storage(settings)
    inference = Inference(load_classifier(settings), settings)
    app.state.storage = storage
    app.state.inference = inference
    log_event(logger, logging.INFO, "service_started")
    try:
        yield
    finally:
        inference.close()
        storage.close()


app = FastAPI(title="KavachAI", lifespan=lifespan)
configure_runtime(app)
app.mount("/metrics", make_asgi_app())


def get_inference(request: Request) -> Inference | None:
    return getattr(request.app.state, "inference", None)


InferenceDependency = Annotated[Inference | None, Depends(get_inference)]


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "Request validation failed"}, status_code=422)


@app.get("/health")
@app.get("/live")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "KavachAI"}


@app.get("/ready")
def readiness(request: Request) -> JSONResponse:
    storage = getattr(request.app.state, "storage", None)
    checks = storage.checks() if storage else {"database": "unavailable", "redis": "unknown"}
    ready = "unavailable" not in checks.values()
    return JSONResponse(
        {"status": "ready" if ready else "unavailable", "checks": checks},
        status_code=200 if ready else 503,
    )


@app.get("/v1/status")
def status(inference: InferenceDependency) -> dict[str, bool]:
    return {
        "model_loaded": inference is not None and inference.classifier.pipeline is not None,
        "policy_configured": inference is not None and inference.classifier.policy is not None,
    }


Text = Annotated[str, Field(min_length=1, max_length=4096)]


class ModerationRequest(BaseModel):
    text: Text

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text must not be blank")
        return value


class BatchRequest(BaseModel):
    items: list[ModerationRequest] = Field(min_length=1, max_length=16)


class ModerationResponse(BaseModel):
    decision: Literal["ALLOW", "REVIEW", "BLOCK"]
    scores: dict[str, float]
    signals: list[str]
    matched_labels: list[str]
    reason: str


@app.post("/v1/moderate", response_model=ModerationResponse)
@app.post("/v1/classify", response_model=ModerationResponse)
async def moderate(body: ModerationRequest, inference: InferenceDependency) -> ModerationResult:
    with latency.time():
        result = (
            await inference.classify(body.text) if inference is not None
            else TextClassifier.review(body.text, "No validated model configured")
        )
    decisions.labels(decision=result["decision"]).inc()
    return result


@app.post("/v1/moderate/batch", response_model=list[ModerationResponse])
async def batch(body: BatchRequest, inference: InferenceDependency) -> list[ModerationResult]:
    return [await moderate(item, inference) for item in body.items]
