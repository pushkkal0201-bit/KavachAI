import asyncio
import hmac
import json
import logging
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated, Literal

from jsonschema.exceptions import SchemaError

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import REGISTRY, Counter, Histogram, make_asgi_app
from pydantic import BaseModel, Field, TypeAdapter, field_validator

from sqlalchemy.exc import SQLAlchemyError

from artifacts import router as artifacts_router
from artifacts import verify_file
from audio import router as audio_router
from audio import run_audio_worker
from audio_model import AudioModelManifest
from authorization import load_auth_policy
from authorization import router as auth_router
from cache import ModerationCache
from advanced import load_local_classifier, load_onnx_classifier
from config import Settings, log_event
from core import ModerationResult, TextClassifier
from decision_delivery import run_delivery_worker
from decision_signing import load_decision_signer
from drift_monitoring import router as drift_router
from evaluation_api import router as evaluation_router
from decision_graph import router as decision_graph_router
from activity import router as activity_router
from browser_sessions import router as browser_session_router
from release_evidence import router as release_evidence_router
from governor import Budget, Governor, QuotaExhausted, read_budget, router as governor_router
from identity import router as identity_router
from deployment_guardian import router as deployment_router
from model_lifecycle import router as model_lifecycle_router
from shadow import prepare_shadow
from shadow import router as shadow_router
from guardrail_pipeline import EnterprisePolicy
from guardrail_pipeline import router as guardrail_pipeline_router
from guardrails import GuardrailAssessment, LocalGuardrailProvider, Stage, assess
from image_analysis import router as image_analysis_router
from image_inference import load_image_scorer
from inference import Inference
from jobs import JobConflict, JobQueue, QueueFull, run_worker
from media import router as media_router
from operations import OperationCollector
from operations import router as operations_router
from policies import router as policy_router
from privacy import router as privacy_router
from privacy_detection import load_recognizer
from privacy_engine import expire_reports
from privacy_engine import router as privacy_engine_router
from reviews import router as review_router
from runtime import configure_runtime
from storage import Storage
from structured_output import OutputSchema, SchemaOutcome
from text_routing import ContextMessage, LinguaDetector, TextRouter
from unified import router as unified_router
from video import router as video_router
from video import run_video_worker

logger = logging.getLogger(__name__)
decisions = Counter("kavach_moderation_decisions_total", "Moderation decisions", ["decision"])
latency = Histogram("kavach_moderation_duration_seconds", "Moderation latency")


def load_classifier(settings: Settings) -> TextClassifier:
    if settings.model_path:
        try:
            if settings.model_sha256:
                artifact = (
                    Path(settings.onnx_graph) if settings.onnx_graph
                    else Path(settings.model_path) / "model.safetensors"
                )
                if not verify_file(artifact, settings.model_sha256):
                    log_event(logger, logging.WARNING, "classifier_artifact_digest_mismatch")
                    return TextClassifier()
            if settings.onnx_graph:
                return TextClassifier(load_onnx_classifier(
                    settings.model_path, settings.onnx_graph, settings.onnx_activation,
                ))
            policy = None
            if settings.policy_path:
                with open(settings.policy_path, encoding="utf-8") as file:
                    policy = json.load(file)
            return TextClassifier(
                load_local_classifier(settings.model_path, settings.model_device), policy, advisory=True,
            )
        except Exception:
            log_event(logger, logging.WARNING, "classifier_configuration_unavailable")
    return TextClassifier()


LanguageCode = Annotated[str, Field(pattern=r"^[a-z]{2}$")]
LanguageModels = Annotated[dict[LanguageCode, str], Field(max_length=4)]
LANGUAGE_MODELS: TypeAdapter[LanguageModels] = TypeAdapter(LanguageModels)


def language_routes(settings: Settings, primary: TextClassifier) -> dict[str, TextClassifier]:
    routes = {settings.model_language: primary} if primary.pipeline is not None else {}
    if settings.language_models_path:
        try:
            with open(settings.language_models_path, encoding="utf-8") as handle:
                model_paths = LANGUAGE_MODELS.validate_json(handle.read(32768))
        except (OSError, ValueError):
            log_event(logger, logging.WARNING, "language_route_configuration_unavailable")
            return routes
        for language, path in model_paths.items():
            if language not in routes:
                classifier = load_classifier(settings.model_copy(update={
                    "model_path": path, "model_sha256": None, "onnx_graph": None, "policy_path": None,
                }))
                if classifier.pipeline is not None:
                    routes[language] = classifier
    return routes


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = getattr(app.state, "configured_settings", None) or Settings()
    logger.setLevel(settings.log_level)
    app.state.decision_signer = load_decision_signer(settings)
    storage = Storage(settings)
    try:
        if settings.managed_identity and not settings.role_keyfile:
            raise RuntimeError("Managed identity requires a named role keyfile")
        app.state.auth_policy = load_auth_policy(settings, storage.engine, require_bound=getattr(app.state, "require_bound", False))
        if settings.resource_governor:
            if app.state.auth_policy is None:
                raise RuntimeError("Resource governance requires a named role keyfile")
            with storage.engine.connect() as conn:
                read_budget(conn)
        app.state.governor = Governor(storage.engine) if settings.resource_governor else None
    except Exception:
        storage.close()
        raise
    cache_version = settings.model_version
    if cache_version and settings.model_sha256:
        cache_version = f"{cache_version}:sha256:{settings.model_sha256}"
    cache_key = settings.cache_secret.get_secret_value() if settings.cache_secret else None
    if cache_key and cache_version and getattr(app.state, "require_bound", False):
        tenant = app.state.auth_policy.tenant
        cache_version = f"tenant:{tenant}:{cache_version}"
        cache_key = hmac.digest(cache_key.encode(), tenant.encode(), "sha256").hex()
    cache = (
        ModerationCache(storage.redis, cache_version, cache_key,
                        settings.cache_ttl)
        if storage.redis is not None and cache_version and cache_key
        else None
    )
    inference = Inference(load_classifier(settings), settings, cache, app.state.governor)
    queue = JobQueue(storage.engine, settings, app.state.auth_policy)
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(queue, inference, stop)) if settings.job_worker else None
    from text_routing import LanguageDetector
    detector: LanguageDetector | None = None
    if settings.indiclid_manifest:
        try:
            from indiclid_adapter import IndicLIDDetector
            detector = IndicLIDDetector.load(Path(settings.indiclid_manifest))
        except Exception:
            log_event(logger, logging.WARNING, "indiclid_configuration_unavailable")
    else:
        try:
            detector = LinguaDetector()
        except (ImportError, RuntimeError):
            detector = None
    router = TextRouter(detector, language_routes(settings, inference.classifier) if detector else {})
    output_schema = None
    if settings.guardrail_output_schema_path:
        try:
            output_schema = OutputSchema(Path(settings.guardrail_output_schema_path))
        except (OSError, ValueError, SchemaError, RecursionError):
            log_event(logger, logging.WARNING, "guardrail_output_schema_unavailable")
    app.state.input_schema = None
    if settings.guardrail_input_schema_path:
        try:
            app.state.input_schema = OutputSchema(Path(settings.guardrail_input_schema_path))
        except (OSError, ValueError, SchemaError, RecursionError):
            log_event(logger, logging.WARNING, "guardrail_input_schema_unavailable")
    app.state.enterprise_guardrail_policy = None
    if settings.guardrail_policy_path:
        try:
            app.state.enterprise_guardrail_policy = EnterprisePolicy.load(Path(settings.guardrail_policy_path))
        except (OSError, ValueError, RecursionError):
            log_event(logger, logging.WARNING, "guardrail_policy_unavailable")
    image_scorer = None
    if settings.image_model_path:
        try:
            image_scorer = load_image_scorer(Path(settings.image_model_path), settings.image_model_sha256)
        except Exception:
            log_event(logger, logging.WARNING, "image_classifier_unavailable")
    audio_available = False
    if settings.audio_model_path and settings.audio_model_manifest:
        try:
            manifest = AudioModelManifest.load(Path(settings.audio_model_manifest))
            manifest.verify(Path(settings.audio_model_path))
            audio_available = find_spec("faster_whisper") is not None
        except (OSError, ValueError):
            log_event(logger, logging.WARNING, "audio_model_unavailable")
    app.state.audio_available = audio_available
    speech_routes = router.routes or (
        language_routes(settings, inference.classifier) if audio_available else {}
    )
    audio_worker = None
    if audio_available and settings.job_worker:
        audio_worker = asyncio.create_task(run_audio_worker(queue, inference, stop, settings, speech_routes))
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    app.state.video_available = bool(ffmpeg and ffprobe)
    video_worker = None
    if ffmpeg and ffprobe and settings.job_worker:
        video_worker = asyncio.create_task(run_video_worker(
            queue, inference, stop, settings, speech_routes, image_scorer, audio_available, ffmpeg, ffprobe,
        ))
    try:
        app.state.privacy_recognizer = load_recognizer(settings)
    except Exception:
        app.state.privacy_recognizer = None
        log_event(logger, logging.WARNING, "privacy_ner_unavailable")
    privacy_worker = asyncio.create_task(expire_reports(storage.engine, stop)) if settings.job_worker else None
    webhook_secret = settings.decision_webhook_secret
    delivery_worker = asyncio.create_task(run_delivery_worker(
        storage.engine, stop, settings.decision_webhook_url,
        webhook_secret.get_secret_value().encode() if webhook_secret else b"",
        governed=settings.resource_governor,
    )) if settings.job_worker else None
    app.state.image_scorer = image_scorer
    app.state.output_schema = output_schema
    app.state.router = router
    app.state.queue = queue
    app.state.settings = settings
    app.state.storage = storage
    app.state.inference = inference
    shadow = await asyncio.to_thread(prepare_shadow, storage.engine, settings)
    app.state.shadow = shadow
    log_event(logger, logging.INFO, "service_started")
    try:
        yield
    finally:
        stop.set()
        if worker is not None:
            await worker
        if audio_worker is not None:
            await audio_worker
        if video_worker is not None:
            await video_worker
        if privacy_worker is not None:
            await privacy_worker
        if delivery_worker is not None:
            await delivery_worker
        app.state.privacy_recognizer = None
        app.state.video_available = False
        app.state.audio_available = False
        app.state.auth_policy = None
        app.state.decision_signer = None
        app.state.inference = None
        app.state.router = None
        app.state.input_schema = None
        app.state.enterprise_guardrail_policy = None
        app.state.output_schema = None
        app.state.image_scorer = None
        app.state.queue = None
        app.state.storage = None
        app.state.settings = None
        app.state.shadow = None
        if shadow is not None:
            await shadow.close()
        inference.close()
        storage.close()


app = FastAPI(title="KavachAI", lifespan=lifespan)
configure_runtime(app)
app.include_router(auth_router)
app.include_router(browser_session_router)
app.include_router(release_evidence_router)
app.include_router(review_router)
app.include_router(media_router)
app.include_router(image_analysis_router)
app.include_router(audio_router)
app.include_router(video_router)
app.include_router(unified_router)
app.include_router(decision_graph_router)
app.include_router(activity_router)
app.include_router(identity_router)
app.include_router(governor_router)
app.include_router(guardrail_pipeline_router)
app.include_router(evaluation_router)
app.include_router(drift_router)
app.include_router(operations_router)
REGISTRY.register(OperationCollector(app.state))
app.include_router(policy_router)
app.include_router(privacy_router)
app.include_router(privacy_engine_router)
app.include_router(artifacts_router)
app.include_router(model_lifecycle_router)
app.include_router(shadow_router)
app.include_router(deployment_router)
app.mount("/metrics", make_asgi_app())
app.mount("/dashboard", StaticFiles(directory=Path(__file__).with_name("dashboard"), html=True), name="dashboard")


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
    ready = checks["database"] == "ok"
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
async def moderate(body: ModerationRequest, inference: InferenceDependency, request: Request) -> ModerationResult:
    with latency.time():
        result = (
            await inference.classify(body.text) if inference is not None
            else TextClassifier.review(body.text, "No validated model configured")
        )
    decisions.labels(decision=result["decision"]).inc()
    shadow = getattr(request.app.state, "shadow", None)
    if shadow is not None:
        budget: Budget | None = getattr(request.state, "resource_budget", None)
        if budget is None:
            shadow.observe(body.text, result["scores"])
        else:
            shadow.observe(body.text, result["scores"], sample_cap=budget.candidate_sample_percent)
    return result


@app.post("/v1/moderate/batch", response_model=list[ModerationResponse])
async def batch(body: BatchRequest, inference: InferenceDependency, request: Request) -> list[ModerationResult]:
    budget: Budget | None = getattr(request.state, "resource_budget", None)
    if budget is not None and len(body.items) > budget.moderation_batch_size:
        raise QuotaExhausted("moderation_batch_size")
    return [await moderate(item, inference, request) for item in body.items]


JobId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class JobSubmission(BaseModel):
    id: str


class JobStatus(JobSubmission):
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    attempts: int
    result: ModerationResponse | None


def get_queue(request: Request) -> JobQueue:
    queue = getattr(request.app.state, "queue", None)
    if queue is None:
        raise HTTPException(503, "Job queue unavailable")
    return queue


QueueDependency = Annotated[JobQueue, Depends(get_queue)]


@app.exception_handler(SQLAlchemyError)
async def storage_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    return JSONResponse({"detail": "Storage unavailable"}, status_code=503)


@app.exception_handler(QuotaExhausted)
async def quota_exhausted(request: Request, exc: QuotaExhausted) -> JSONResponse:
    retry = {"Retry-After": "1"} if exc.quota in {"inference_concurrency", "webhook_capacity"} else {}
    return JSONResponse({"detail": "Tenant quota exhausted", "quota": exc.quota}, status_code=429, headers=retry)


@app.exception_handler(QueueFull)
async def queue_full(request: Request, exc: QueueFull) -> JSONResponse:
    return JSONResponse({"detail": "Job queue full", "quota": "job_capacity"}, status_code=429, headers={"Retry-After": "1"})


@app.post("/v1/jobs", response_model=JobSubmission, status_code=202)
def submit_job(body: ModerationRequest, request: Request, queue: QueueDependency) -> JobSubmission:
    return JobSubmission(id=queue.submit(body.text, actor=getattr(request.state, "principal", None)))


@app.get("/v1/jobs/{ident}", response_model=JobStatus)
def job_status(ident: JobId, queue: QueueDependency) -> JobStatus:
    result = queue.status(ident)
    if result is None:
        raise HTTPException(404, "Job not found")
    return JobStatus.model_validate(result)


@app.post("/v1/jobs/{ident}/{action}", status_code=204, response_class=Response)
def change_job(ident: JobId, action: Literal["cancel", "retry"], queue: QueueDependency) -> Response:
    try:
        found = queue.change(ident, action)
    except JobConflict:
        raise HTTPException(409, "Job state does not allow this operation") from None
    if not found:
        raise HTTPException(404, "Job not found")
    return Response(status_code=204)


class GuardrailRequest(ModerationRequest):
    stage: Stage


@app.post("/v1/guardrails/check", response_model=GuardrailAssessment)
def check_guardrail(body: GuardrailRequest) -> GuardrailAssessment:
    return assess(LocalGuardrailProvider(), body.text, body.stage)


class StructuredOutputAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    schema_outcome: SchemaOutcome
    guardrails: GuardrailAssessment


@app.post("/v1/guardrails/check/structured", response_model=StructuredOutputAssessment)
def check_structured_output(body: ModerationRequest, request: Request) -> StructuredOutputAssessment:
    schema: OutputSchema | None = getattr(request.app.state, "output_schema", None)
    return StructuredOutputAssessment(
        schema_outcome=schema.assess(body.text) if schema else "schema_unavailable",
        guardrails=assess(LocalGuardrailProvider(), body.text, "output"),
    )


class ContextRequest(ModerationRequest):
    context: list[Text] = Field(default_factory=list, max_length=4)
    score_context: bool = False


class ContextResponse(ModerationResponse):
    language: str | None
    context_messages: list[ContextMessage]


@app.post("/v1/moderate/context", response_model=ContextResponse)
async def moderate_context(
    body: ContextRequest, request: Request, inference: InferenceDependency,
) -> ContextResponse:
    router = getattr(request.app.state, "router", None)
    if inference is None or router is None:
        result = TextRouter(None, {}).classify(body.text, body.context, score_context=body.score_context)
    else:
        result = await inference.contextual(router, body.text, body.context, score_context=body.score_context)
    return ContextResponse(
        language=result.language, context_messages=result.context_messages, **result.moderation,
    )
