"""Advisory model registration, evaluation linkage and independent review."""

import hmac
import re
from pathlib import Path
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, case, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from artifacts import ArtifactManifest, AuditKey, Digest, read_artifact, signature, verify_file
from authorization import Identifier, Principal
from evaluation_api import EvaluationRun, RunId
from evaluation_comparison import compare_reports
from reviews import Database
from storage import artifacts, evaluation_runs, model_version_events, model_versions, service_metadata

router = APIRouter(prefix="/v1/model-lifecycle")
State = Literal["candidate", "advisory_approved", "rejected", "revoked", "expired", "retired"]
Label = Annotated[str, Field(min_length=1, max_length=64)]
Language = Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]


class ModelCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sha256: Digest
    family: Identifier
    summary: str = Field(min_length=1, max_length=600)
    limitations: str = Field(min_length=1, max_length=1200)
    runtime: Literal["transformers", "onnxruntime"]
    device: Literal["cpu", "cuda"] = "cpu"
    minimum_ram_mib: int = Field(ge=1, le=1_000_000)
    languages: list[Language] = Field(default_factory=list, max_length=64)
    labels: dict[Label, Label] = Field(min_length=1, max_length=100)
    training_reference: str | None = Field(default=None, max_length=256)
    evaluation_id: RunId


class ModelVersion(BaseModel):
    card: ModelCard
    artifact: ArtifactManifest
    dataset_sha256: Digest
    dataset_kind: Literal["synthetic", "representative"]
    submitter: Identifier
    status: State
    expires_at: float | None
    serving_eligible: Literal[False] = False


class ReviewAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve_advisory", "reject", "revoke"]
    reason: str = Field(min_length=1, max_length=400)
    validity_days: int = Field(default=30, ge=1, le=90)


def actor(request: Request, *roles: str) -> Principal:
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None or principal.role not in roles:
        raise HTTPException(403, "Named lifecycle role required")
    return principal


def lock(conn: Connection) -> None:
    conn.execute(update(service_metadata).where(service_metadata.c.key == "job_queue_lock").values(value="1"))


def evidence(conn: Connection, ident: str, digest: str, revision: str) -> EvaluationRun:
    raw = conn.scalar(select(evaluation_runs.c.report).where(evaluation_runs.c.id == ident))
    if raw is None:
        raise HTTPException(409, "Evaluation evidence required")
    run = EvaluationRun.model_validate(raw)
    if (run.model_sha256 != digest or run.report.get("model_revision") != revision
            or run.report.get("dataset_kind") not in {"synthetic", "representative"}
            or not isinstance(run.report.get("dataset_sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", run.report["dataset_sha256"])):
        raise HTTPException(409, "Evaluation provenance does not match this artifact")
    return run


def check_file(request: Request, artifact: ArtifactManifest) -> None:
    directory = request.app.state.settings.model_artifact_directory
    if not directory:
        raise HTTPException(503, "Local artifact directory is required")
    source = Path(directory) / f"{artifact.sha256}.{artifact.format}"
    try:
        valid = (not source.is_symlink() and source.is_file()
                 and 0 < source.stat().st_size <= 2 * 1024**3 and verify_file(source, artifact.sha256))
    except OSError:
        valid = False
    if not valid:
        raise HTTPException(409, "Local artifact is missing or its digest does not match")


def append_event(conn: Connection, digest: str, current: Principal, action: str, data: dict, key: bytes) -> None:
    event = {
        "id": uuid4().hex, "sha256": digest, "actor": current.model_dump(), "action": action,
        "occurred_at": time(), "payload": data,
    }
    conn.execute(model_version_events.insert().values(
        id=event["id"], sha256=digest, event=event, signature=signature(event, key),
    ))


def load_version(conn: Connection, digest: str) -> ModelVersion:
    row = conn.execute(select(model_versions).where(model_versions.c.sha256 == digest)).mappings().first()
    if not row:
        raise HTTPException(404, "Model version not found")
    artifact = read_artifact(conn, digest)
    snapshot = row["card"]
    state = row["state"]
    if artifact.status == "retired":
        state = "retired"
    elif state == "advisory_approved" and row["expires_at"] <= time():
        state = "expired"
    return ModelVersion(
        card=ModelCard.model_validate(snapshot["card"]), artifact=ArtifactManifest.model_validate(artifact.model_dump()),
        dataset_sha256=snapshot["dataset_sha256"], dataset_kind=snapshot["dataset_kind"],
        status=state, expires_at=row["expires_at"], submitter=row["submitter"],
    )


@router.post("/versions", status_code=201)
def submit(body: ModelCard, request: Request, engine: Database, key: AuditKey) -> ModelVersion:
    current = actor(request, "administrator", "ml_engineer")
    with engine.connect() as conn:
        artifact = read_artifact(conn, body.sha256)
    check_file(request, artifact)
    expected = "onnxruntime" if artifact.format == "onnx" else "transformers"
    if body.runtime != expected:
        raise HTTPException(409, "Runtime must match artifact format")
    try:
        with engine.begin() as conn:
            lock(conn)
            artifact_state = conn.scalar(select(artifacts.c.status).where(
                artifacts.c.sha256 == body.sha256,
            ).with_for_update())
            if artifact_state != "registered":
                raise HTTPException(409, "Artifact must be registered")
            run = evidence(conn, body.evaluation_id, body.sha256, artifact.revision)
            snapshot = {"card": body.model_dump(), "dataset_sha256": run.report["dataset_sha256"],
                        "dataset_kind": run.report["dataset_kind"]}
            conn.execute(model_versions.insert().values(
                sha256=body.sha256, family=body.family, revision=artifact.revision,
                card=snapshot, submitter=current.principal, state="candidate",
            ))
            append_event(conn, body.sha256, current, "submitted", snapshot, key)
            return load_version(conn, body.sha256)
    except IntegrityError:
        raise HTTPException(409, "Model family revision or digest already registered") from None


@router.get("/versions")
def list_versions(request: Request, engine: Database, key: AuditKey, family: Identifier | None = None) -> list[ModelVersion]:
    actor(request, "administrator", "ml_engineer", "auditor")
    query = select(model_versions.c.sha256)
    if family is not None:
        query = query.where(model_versions.c.family == family)
    with engine.connect() as conn:
        ids = conn.scalars(query.order_by(model_versions.c.family, model_versions.c.revision).limit(100)).all()
        return [load_version(conn, digest) for digest in ids]


class ModelVersionPage(BaseModel):
    items: list[ModelVersion]
    next_cursor: Digest | None


@router.get("/versions/page", response_model=ModelVersionPage)
def page_versions(
    request: Request, engine: Database, key: AuditKey,
    family: Identifier | None = None, status: State | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Digest | None = None,
) -> ModelVersionPage:
    actor(request, "administrator", "ml_engineer", "auditor")
    digest = model_versions.c.sha256
    query = select(digest).join(artifacts, artifacts.c.sha256 == digest)
    if family is not None:
        query = query.where(model_versions.c.family == family)
    if status is not None:
        effective = case(
            (artifacts.c.status == "retired", "retired"),
            (and_(model_versions.c.state == "advisory_approved",
                  model_versions.c.expires_at <= time()), "expired"),
            else_=model_versions.c.state,
        )
        query = query.where(effective == status)
    if cursor is not None:
        query = query.where(digest > cursor)
    with engine.connect() as conn:
        ids = conn.scalars(query.order_by(digest).limit(limit + 1)).all()
        items = [load_version(conn, ident) for ident in ids[:limit]]
    return ModelVersionPage(items=items, next_cursor=ids[limit - 1] if len(ids) > limit else None)


@router.get("/versions/{digest}")
def get_version(digest: Digest, request: Request, engine: Database, key: AuditKey) -> ModelVersion:
    actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        return load_version(conn, digest)


@router.post("/versions/{digest}/review")
def review(digest: Digest, body: ReviewAction, request: Request, engine: Database, key: AuditKey) -> ModelVersion:
    current = actor(request, "administrator")
    if body.action == "approve_advisory":
        version = get_version(digest, request, engine, key)
        check_file(request, version.artifact)
    with engine.begin() as conn:
        lock(conn)
        conn.execute(select(artifacts.c.status).where(artifacts.c.sha256 == digest).with_for_update())
        version = load_version(conn, digest)
        if current.principal == version.submitter:
            raise HTTPException(403, "Independent reviewer required")
        required = {"advisory_approved", "expired"} if body.action == "revoke" else {"candidate"}
        if version.status not in required:
            raise HTTPException(409, "Model version is not in a reviewable state")
        deadline = None
        if body.action == "approve_advisory":
            report = evidence(conn, version.card.evaluation_id, digest, version.artifact.revision).report
            categories = report.get("categories", {})
            if not categories or any(
                group.get("validation_missing") != 0 or group.get("test_missing") != 0
                or not group.get("validation_rows") or not group.get("test_rows")
                for group in categories.values()
            ):
                raise HTTPException(409, "Evaluation coverage is incomplete")
            deadline = time() + body.validity_days * 86400
        state = {"approve_advisory": "advisory_approved", "reject": "rejected", "revoke": "revoked"}[body.action]
        conn.execute(update(model_versions).where(model_versions.c.sha256 == digest)
                     .values(state=state, expires_at=deadline))
        append_event(conn, digest, current, body.action, {"reason": body.reason, "expires_at": deadline}, key)
        return load_version(conn, digest)


@router.get("/versions/{digest}/events")
def history(digest: Digest, request: Request, engine: Database, key: AuditKey) -> list[dict]:
    actor(request, "administrator", "ml_engineer", "auditor")
    with engine.connect() as conn:
        load_version(conn, digest)
        rows = conn.execute(select(model_version_events).where(model_version_events.c.sha256 == digest))
        events = []
        for row in rows:
            if (row.event.get("id") != row.id or row.event.get("sha256") != digest
                    or not hmac.compare_digest(signature(row.event, key), row.signature)):
                raise HTTPException(409, "Lifecycle event signature verification failed")
            events.append({"event": row.event, "verified": True})
    return sorted(events, key=lambda item: (item["event"]["occurred_at"], item["event"]["id"]))


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline: Digest
    metric_tolerance: float = Field(default=0.02, ge=0, le=1)
    latency_tolerance: float = Field(default=0.2, ge=0, le=10)


@router.post("/versions/{digest}/comparisons", status_code=201)
def compare_version(
    digest: Digest, body: ComparisonRequest, request: Request, engine: Database, key: AuditKey,
) -> dict:
    current = actor(request, "administrator", "ml_engineer")
    with engine.begin() as conn:
        lock(conn)
        baseline = load_version(conn, body.baseline)
        candidate = load_version(conn, digest)
        if baseline.card.family != candidate.card.family or body.baseline == digest:
            raise HTTPException(409, "Comparison requires distinct versions of the same model family")
        previous = evidence(conn, baseline.card.evaluation_id, body.baseline, baseline.artifact.revision)
        proposed = evidence(conn, candidate.card.evaluation_id, digest, candidate.artifact.revision)
        try:
            comparison = compare_reports(previous.report, proposed.report, body.metric_tolerance)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        latency_regression = None
        if (previous.sample_count == proposed.sample_count and previous.sample_count > 0
                and 0 < previous.elapsed_seconds < float("inf") and 0 < proposed.elapsed_seconds < float("inf")):
            latency_regression = proposed.elapsed_seconds > previous.elapsed_seconds * (1 + body.latency_tolerance)
        if latency_regression:
            comparison["status"] = "regression"
        elif latency_regression is None and comparison["status"] == "no_detected_regression":
            comparison["status"] = "inconclusive"
        comparison.update(
            comparison_id=uuid4().hex, baseline_sha256=body.baseline, candidate_sha256=digest,
            baseline_evaluation_id=previous.id, candidate_evaluation_id=proposed.id,
            baseline_elapsed_seconds=previous.elapsed_seconds, candidate_elapsed_seconds=proposed.elapsed_seconds,
            latency_tolerance=body.latency_tolerance, latency_regression=latency_regression,
        )
        append_event(conn, digest, current, "compared", comparison, key)
        return comparison
