"""Advisory multimodal decisions with persistent signal provenance."""

import asyncio
import hmac
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.engine import Connection

from artifacts import Digest
from audio import AudioAssessment, Finding, JobId
from authorization import Principal
from config import Settings
from core import TextClassifier
from decision_delivery import RETENTION, enqueue, lock_delivery, serialize
from decision_signing import DecisionSigner, Signature, VerificationStatus
from deployment_guardian import State as DeploymentState
from deployment_guardian import read_current, runtime_pair
from evaluation_api import RunId
from governor import Budget
from guardrails import SIGNALS, LocalGuardrailProvider, Signal, Stage, assess
from inference import Inference
from jobs import JobKind, JobQueue
from media import MediaRequest, moderate_image
from privacy_engine import CATEGORIES, inspect_entities
from policies import PolicyId, PolicyVersion, RiskAssessment, evaluate_risk, select_policy
from reviews import Database, ReviewSubmission, create_review
from storage import decision_idempotency, decisions
from video import VideoAssessment

router = APIRouter(prefix="/v1/decisions")
Source = Literal["text", "image", "audio", "video", "guardrail", "privacy"]
Coverage = Literal["model", "heuristic", "partial", "unavailable", "empty"]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1, max_length=4096)]
DecisionId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
CATEGORY_ALIASES = {
    "toxic": "toxicity",
    "toxicity": "toxicity",
    "severe_toxic": "severe_toxicity",
    "severe_toxicity": "severe_toxicity",
    "obscene": "obscenity",
    "obscenity": "obscenity",
    "threat": "threat",
    "insult": "insult",
    "identity_hate": "identity_hate",
    "identity_attack": "identity_hate",
    "nsfw": "explicit_content",
    "spam": "spam",
    "harassment": "harassment",
}


class Aggregation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: dict[Source, Annotated[float, Field(gt=0, le=10, allow_inf_nan=False)]] = Field(default_factory=dict)
    disagreement_gap: float = Field(default=0.4, gt=0, le=1, allow_inf_nan=False)


class GuardrailInput(BaseModel):
    text: Text
    stage: Stage


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Text | None = None
    image: MediaRequest | None = None
    audio_job_id: JobId | None = None
    video_job_id: JobId | None = None
    guardrail: GuardrailInput | None = None
    privacy_text: Text | None = None
    policy_id: PolicyId | None = None
    aggregation: Aggregation = Field(default_factory=Aggregation)

    @model_validator(mode="after")
    def input_required(self) -> "DecisionRequest":
        if all(value is None for value in (
            self.text, self.image, self.audio_job_id, self.video_job_id, self.guardrail, self.privacy_text,
        )):
            raise ValueError("At least one input is required")
        for text in (self.text, self.privacy_text, self.guardrail.text if self.guardrail else None):
            if text is not None and not text.strip():
                raise ValueError("Text must not be blank")
        return self


class Evidence(BaseModel):
    source: Source
    coverage: Coverage
    scores: dict[str, Score] = Field(default_factory=dict)
    signals: list[Signal] = Field(default_factory=list)
    models: dict[str, str] = Field(default_factory=dict)
    entity_counts: dict[str, int] = Field(default_factory=dict)
    reference: str | None = None
    unknown_model_version: bool = False


class CategoryResult(BaseModel):
    score: Score
    contributions: dict[Source, Score]
    disagreement: bool


class DecisionAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    categories: dict[str, CategoryResult]
    uncertainties: list[str]
    policy: RiskAssessment


class TextDeploymentReference(BaseModel):
    id: RunId
    revision: int
    state: DeploymentState
    champion_sha256: Digest
    candidate_sha256: Digest
    approval_id: RunId | None
    champion_evaluation_id: RunId | None
    candidate_evaluation_id: RunId | None
    runtime: Literal["onnxruntime"]
    assignment: Literal["champion_only"] = "champion_only"


class Passport(BaseModel):
    id: DecisionId
    created_at: float
    review_id: str
    schema_version: Literal[1] = 1
    evidence: list[Evidence]
    aggregation: Aggregation
    policy_snapshot: PolicyVersion | None
    assessment: DecisionAssessment
    signature: Signature | None = None
    actor: Principal | None = None
    text_deployment: TextDeploymentReference | None = None


def known_signals(values: list[str]) -> list[Signal]:
    return sorted(value for value in SIGNALS if value in values)


def normalize(scores: dict[str, float]) -> dict[str, float]:
    normalized: dict[str, float] = {}
    for name, value in scores.items():
        canonical = CATEGORY_ALIASES.get(name.lower())
        if canonical:
            normalized[canonical] = max(normalized.get(canonical, 0), value)
    return normalized


def collapse_findings(findings: list[Finding]) -> tuple[dict[str, float], list[str]]:
    scores: dict[str, float] = {}
    signals: set[str] = set()
    for finding in findings:
        for key, value in finding.moderation["scores"].items():
            scores[key] = max(scores.get(key, 0), value)
        signals.update(finding.moderation["signals"])
    return scores, sorted(signals)


def calculate(
    evidence: list[Evidence], aggregation: Aggregation, policy: PolicyVersion | None,
) -> DecisionAssessment:
    by_category: dict[str, dict[Source, float]] = {}
    uncertainties = ["Unvalidated signals require human review"]
    flags: list[Signal] = []
    for item in evidence:
        flags.extend(item.signals)
        if item.coverage != "model":
            uncertainties.append(f"{item.source}: {item.coverage} coverage")
        if item.unknown_model_version or (item.scores and not item.models):
            uncertainties.append(f"{item.source}: artifact version unavailable")
        for key, score in item.scores.items():
            by_category.setdefault(key, {})[item.source] = score
    categories = {}
    for category, scores in sorted(by_category.items()):
        weights = {source: aggregation.weights.get(source, 1.0) for source in scores}
        weighted = sum(scores[source] * weights[source] for source in scores) / sum(weights.values())
        disagreement = max(scores.values()) - min(scores.values()) >= aggregation.disagreement_gap
        if disagreement:
            uncertainties.append(f"{category}: source disagreement")
        categories[category] = CategoryResult(
            score=min(1, max(0, weighted)), contributions=scores, disagreement=disagreement,
        )
    if not categories:
        uncertainties.append("No compatible category scores available")
    return DecisionAssessment(
        categories=categories, uncertainties=uncertainties,
        policy=evaluate_risk(flags, policy),
    )


def audio_coverage(audio: AudioAssessment) -> Coverage:
    if audio.coverage == "no_speech":
        return "empty"
    if all(finding.coverage == "classifier" for finding in audio.findings):
        return "model"
    if any(finding.coverage == "classifier" for finding in audio.findings):
        return "partial"
    return "heuristic"


def speech_artifacts(audio: AudioAssessment) -> dict[str, str]:
    return {key: value for key, value in {
        "speech_revision": audio.revision, "speech_manifest": audio.manifest_digest,
        "speech_text_version": audio.text_model_version, "speech_text_sha256": audio.text_model_sha256,
    }.items() if value is not None}


def media_evidence(queue: JobQueue | None, kind: JobKind, reference: str) -> Evidence:
    source: Literal["audio", "video"] = "audio" if kind == "audio" else "video"
    row = queue.status(reference, kind) if queue else None
    if not row or row["status"] != "succeeded" or row["result"] is None:
        return Evidence(source=source, coverage="unavailable", reference=reference)
    if source == "audio":
        audio = AudioAssessment.model_validate(row["result"])
        scores, flags = collapse_findings(audio.findings)
        return Evidence(
            source=source, coverage=audio_coverage(audio), scores=normalize(scores),
            signals=known_signals(flags), models=speech_artifacts(audio), reference=reference,
            unknown_model_version=bool(scores) and not (audio.text_model_version or audio.text_model_sha256),
        )
    video = VideoAssessment.model_validate(row["result"])
    normalized: dict[str, float] = {}
    for key, value in video.scores.items():
        for category, score in normalize({key.partition(".")[2]: value}).items():
            normalized[category] = max(normalized.get(category, 0), score)
    model_info = speech_artifacts(video.audio) if video.audio else {}
    for key, version in {
        "image_sha256": video.image_model_sha256, "subtitle_version": video.subtitle_model_version,
        "subtitle_sha256": video.subtitle_model_sha256,
    }.items():
        if version is not None:
            model_info[key] = version
    missing_model = (
        any(key.startswith("image.") for key in video.scores) and not video.image_model_sha256
    ) or (
        any(key.startswith("subtitle.") for key in video.scores)
        and not (video.subtitle_model_version or video.subtitle_model_sha256)
    ) or (
        any(key.startswith("speech.") for key in video.scores)
        and not (video.audio and (video.audio.text_model_version or video.audio.text_model_sha256))
    )
    missing = any(value in {"unavailable", "heuristics"} for value in video.coverage.values())
    missing |= video.audio_tracks > 1 or video.subtitle_tracks > 1
    missing |= video.audio is not None and audio_coverage(video.audio) in {"heuristic", "partial"}
    has_coverage = any(value not in {"absent", "unavailable"} for value in video.coverage.values())
    coverage: Coverage = "model" if normalized else "heuristic"
    if not has_coverage:
        coverage = "unavailable"
    elif missing:
        coverage = "partial"
    return Evidence(
        source=source, coverage=coverage, scores=normalized, signals=known_signals(video.signals),
        models=model_info, reference=reference, unknown_model_version=missing_model,
    )


async def collect(body: DecisionRequest, request: Request) -> list[Evidence]:
    inference: Inference | None = getattr(request.app.state, "inference", None)
    settings: Settings = getattr(request.app.state, "settings", None) or Settings()
    queue: JobQueue | None = getattr(request.app.state, "queue", None)
    evidence = []
    if body.text is not None:
        result = await inference.classify(body.text, use_cache=False) if inference else (
            TextClassifier.review(body.text, "Inference unavailable")
        )
        model_info = {}
        if settings.model_version:
            model_info["version"] = settings.model_version
        if settings.model_sha256:
            model_info["sha256"] = settings.model_sha256
        evidence.append(Evidence(
            source="text", coverage="model" if result["scores"] else "heuristic",
            scores=normalize(result["scores"]), signals=known_signals(result["signals"]),
            models=model_info if result["scores"] else {},
        ))
    if body.image is not None:
        result_image = await moderate_image(body.image, request)
        evidence.append(Evidence(
            source="image", coverage="model" if result_image.coverage == "classifier" else "unavailable",
            scores=normalize(result_image.scores),
            models={"sha256": settings.image_model_sha256}
            if settings.image_model_sha256 and result_image.scores else {},
        ))
    if body.audio_job_id is not None:
        evidence.append(await asyncio.to_thread(media_evidence, queue, "audio", body.audio_job_id))
    if body.video_job_id is not None:
        evidence.append(await asyncio.to_thread(media_evidence, queue, "video", body.video_job_id))
    if body.guardrail is not None:
        guardrail = assess(LocalGuardrailProvider(), body.guardrail.text, body.guardrail.stage)
        evidence.append(Evidence(
            source="guardrail", coverage=guardrail.coverage, signals=[signal.category for signal in guardrail.signals],
        ))
    if body.privacy_text is not None:
        entities, coverage = await inspect_entities(body.privacy_text, CATEGORIES, request)
        counts: dict[str, int] = {}
        for entity in entities:
            counts[entity.category] = counts.get(entity.category, 0) + 1
        evidence.append(Evidence(
            source="privacy", coverage="partial" if coverage == "unavailable" else "heuristic",
            signals=known_signals([f"possible_{category}" for category in counts]),
            entity_counts=counts,
        ))
    return evidence


def public_record(stored: dict) -> dict:
    passport = Passport.model_validate(stored)
    # Preserve the exact signed field set across schema extensions.
    return stored if passport.signature else passport.model_dump(mode="json")


def existing_decision(conn: Connection, token: str, digest: str) -> dict | None:
    row = conn.execute(select(decision_idempotency.c.payload_digest, decisions.c.record).join(
        decisions, decisions.c.id == decision_idempotency.c.decision_id,
    ).where(
        decision_idempotency.c.key == token, decision_idempotency.c.expires_at > time(),
    )).first()
    if row is None:
        return None
    if not hmac.compare_digest(row.payload_digest, digest):
        raise HTTPException(409, "Idempotency key already used for a different request")
    return public_record(row.record)


def text_deployment_reference(
    conn: Connection, evidence: list[Evidence], settings: Settings, principal: Principal | None,
) -> TextDeploymentReference | None:
    champion, candidate = settings.model_sha256, settings.shadow_candidate_sha256
    if principal is None or not (champion and candidate and settings.onnx_graph and settings.audit_key):
        return None
    if not any(item.source == "text" and item.models.get("sha256") == champion for item in evidence):
        return None
    row = runtime_pair(conn, champion, candidate)
    if row is None or row["tenant"] != principal.tenant:
        return None
    item = read_current(conn, row, settings.audit_key.get_secret_value().encode())
    return TextDeploymentReference(
        id=item.id, revision=item.revision, state=item.state,
        champion_sha256=champion, candidate_sha256=candidate, approval_id=item.approval,
        champion_evaluation_id=item.champion_evaluation, candidate_evaluation_id=item.candidate_evaluation,
        runtime="onnxruntime",
    )


def persist(
    body: DecisionRequest, evidence: list[Evidence], engine: Database, signer: DecisionSigner | None,
    settings: Settings, idempotency: tuple[str, str] | None, principal: Principal | None,
) -> dict:
    ident = uuid4()
    with engine.begin() as conn:
        if idempotency is not None or (settings.resource_governor and settings.decision_webhook_url):
            lock_delivery(conn)
        if idempotency is not None:
            existing = existing_decision(conn, *idempotency)
            if existing is not None:
                return existing
        policy = select_policy(conn, body.policy_id)
        review = create_review(ReviewSubmission(content_ref=ident, category="moderation"), conn)
        record = Passport(
            id=ident.hex, created_at=time(), review_id=review.id, evidence=evidence,
            aggregation=body.aggregation, policy_snapshot=policy,
            assessment=calculate(evidence, body.aggregation, policy), actor=principal,
            text_deployment=text_deployment_reference(conn, evidence, settings, principal),
        )
        if signer:
            record.signature = signer.sign(record.model_dump(mode="json"))
        document = record.model_dump(mode="json")
        conn.execute(decisions.insert().values(
            id=record.id, created_at=record.created_at, record=document,
        ))
        if idempotency is not None:
            token, digest = idempotency
            conn.execute(decision_idempotency.delete().where(decision_idempotency.c.key == token))
            conn.execute(decision_idempotency.insert().values(
                key=token, payload_digest=digest, decision_id=record.id, expires_at=record.created_at + RETENTION,
            ))
        if settings.decision_webhook_url:
            enqueue(conn, settings.decision_webhook_url, record.id, record.review_id, record.created_at,
                    governed=settings.resource_governor)
    return document


@router.post("", status_code=201, response_model=Passport)
async def create_decision(
    body: DecisionRequest, request: Request, engine: Database,
    idempotency_key: Annotated[str | None, Header(pattern=r"^[a-zA-Z0-9_.-]{8,128}$")] = None,
) -> JSONResponse:
    budget: Budget | None = getattr(request.state, "resource_budget", None)
    if budget is not None and body.image is not None and len(body.image.data) > budget.media_body_bytes:
        raise HTTPException(413, "Encoded image exceeds the tenant media cap")
    settings: Settings = request.app.state.settings
    principal: Principal | None = getattr(request.state, "principal", None)
    idempotency = None
    if idempotency_key:
        if settings.decision_idempotency_key is None:
            raise HTTPException(503, "Idempotent decision submission unavailable")
        secret = settings.decision_idempotency_key.get_secret_value().encode()
        scope = f"{principal.tenant}:{principal.principal}:" if principal else ""
        token = hmac.digest(secret, f"key:{scope}{idempotency_key}".encode(), "sha256").hex()
        digest = hmac.digest(secret, b"body:" + serialize(body.model_dump(mode="json")), "sha256").hex()
        idempotency = (token, digest)

        def cached() -> dict | None:
            with engine.connect() as conn:
                return existing_decision(conn, token, digest)

        existing = await asyncio.to_thread(cached)
        if existing is not None:
            return JSONResponse(existing, status_code=201)

    evidence = await collect(body, request)
    signer: DecisionSigner | None = request.app.state.decision_signer
    result = await asyncio.to_thread(
        persist, body, evidence, engine, signer, settings, idempotency, principal,
    )
    return JSONResponse(result, status_code=201)


@router.get("", response_model=list[Passport])
def list_decisions(engine: Database) -> JSONResponse:
    with engine.connect() as conn:
        rows = conn.scalars(select(decisions.c.record).order_by(
            decisions.c.created_at.desc(), decisions.c.id.desc(),
        ).limit(100))
        return JSONResponse([public_record(row) for row in rows])


def read_raw_decision(ident: str, engine: Database) -> dict:
    with engine.connect() as conn:
        row = conn.scalar(select(decisions.c.record).where(decisions.c.id == ident))
    if row is None:
        raise HTTPException(404, "Decision not found")
    return row


@router.get("/{ident}", response_model=Passport)
def read_decision(ident: DecisionId, engine: Database) -> JSONResponse:
    return JSONResponse(public_record(read_raw_decision(ident, engine)))


class Verification(BaseModel):
    status: VerificationStatus
    key_id: str | None = None


@router.get("/{ident}/verify")
def verify_decision(ident: DecisionId, request: Request, engine: Database) -> Verification:
    return verify_record(ident, read_raw_decision(ident, engine), request.app.state.decision_signer)


def verify_record(ident: str, record: dict, signer: DecisionSigner | None) -> Verification:
    if record.get("id") != ident:
        return Verification(status="invalid")
    if record.get("signature") is None:
        return Verification(status="unsigned")
    try:
        signature = Signature.model_validate(record["signature"])
    except ValidationError:
        return Verification(status="invalid")
    status = signer.verify(record, signature) if signer else "unknown_key"
    return Verification(status=status, key_id=signature.key_id)


@router.post("/{ident}/replay")
def replay(ident: DecisionId, engine: Database) -> DecisionAssessment:
    record = Passport.model_validate(read_raw_decision(ident, engine))
    return calculate(record.evidence, record.aggregation, record.policy_snapshot)
