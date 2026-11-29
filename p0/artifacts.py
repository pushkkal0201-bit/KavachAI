"""Local integrity checks and signed model registry operations."""
import argparse
import hashlib
import hmac
import json
from pathlib import Path
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from config import Settings
from reviews import Database
from storage import artifact_audit, artifacts

router = APIRouter(prefix="/v1/models")
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ArtifactManifest(BaseModel):
    sha256: Digest
    source: HttpUrl
    revision: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,128}$")
    license: str = Field(pattern=r"^[a-zA-Z0-9.+-]{1,64}$")
    format: Literal["safetensors", "onnx"]

    @field_validator("source")
    @classmethod
    def public_source(cls, source: HttpUrl) -> HttpUrl:
        if source.scheme != "https" or any((source.username, source.password, source.query, source.fragment)):
            raise ValueError("Use a credential-free HTTPS source")
        return source


class ArtifactRecord(ArtifactManifest):
    status: Literal["registered", "retired"]


class AuditEvent(BaseModel):
    id: str
    sha256: Digest
    operation: Literal["registered", "retired"]
    occurred_at: float
    manifest: ArtifactManifest


class VerifiedEvent(BaseModel):
    event: AuditEvent
    verified: bool


def require_operator(request: Request) -> bytes:
    settings: Settings | None = getattr(request.app.state, "settings", None)
    if not settings or settings.operator_key is None or settings.audit_key is None:
        raise HTTPException(503, "Model registry operator access unavailable")
    key = request.headers.get("x-operator-key", "").encode()
    if not hmac.compare_digest(key, settings.operator_key.get_secret_value().encode()):
        raise HTTPException(403, "Operator access required")
    return settings.audit_key.get_secret_value().encode()


AuditKey = Annotated[bytes, Depends(require_operator)]


def signature(event: dict, key: bytes) -> str:
    payload = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hmac.digest(key, payload, "sha256").hex()


def append_event(conn: Connection, artifact: ArtifactRecord, key: bytes) -> None:
    event = AuditEvent(
        id=uuid4().hex, sha256=artifact.sha256, operation=artifact.status, occurred_at=time(),
        manifest=ArtifactManifest.model_validate(artifact.model_dump()),
    )
    data = event.model_dump(mode="json")
    conn.execute(artifact_audit.insert().values(
        id=event.id, sha256=event.sha256, event=data, signature=signature(data, key),
    ))


@router.post("", status_code=201)
def register(body: ArtifactManifest, engine: Database, key: AuditKey) -> ArtifactRecord:
    record = ArtifactRecord(**body.model_dump(), status="registered")
    try:
        with engine.begin() as conn:
            conn.execute(artifacts.insert().values(
                sha256=body.sha256, manifest=body.model_dump(mode="json"), status=record.status,
            ))
            append_event(conn, record, key)
    except IntegrityError:
        raise HTTPException(409, "Model digest already registered") from None
    return record


def read_artifact(conn: Connection, sha256: str) -> ArtifactRecord:
    row = conn.execute(select(artifacts).where(artifacts.c.sha256 == sha256)).first()
    if row is None:
        raise HTTPException(404, "Model artifact not found")
    return ArtifactRecord(**row.manifest, status=row.status)


@router.get("")
def list_artifacts(engine: Database, key: AuditKey) -> list[ArtifactRecord]:
    with engine.connect() as conn:
        rows = conn.execute(select(artifacts).order_by(artifacts.c.sha256).limit(100))
        return [ArtifactRecord(**row.manifest, status=row.status) for row in rows]


@router.get("/{sha256}")
def get_artifact(sha256: Digest, engine: Database, key: AuditKey) -> ArtifactRecord:
    with engine.connect() as conn:
        return read_artifact(conn, sha256)


@router.put("/{sha256}/retire")
def retire(sha256: Digest, engine: Database, key: AuditKey) -> ArtifactRecord:
    with engine.begin() as conn:
        changed = conn.execute(update(artifacts).where(
            artifacts.c.sha256 == sha256, artifacts.c.status == "registered",
        ).values(status="retired"))
        record = read_artifact(conn, sha256)
        if changed.rowcount == 1:
            append_event(conn, record, key)
    return record


@router.get("/{sha256}/audit")
def audit(sha256: Digest, engine: Database, key: AuditKey) -> list[VerifiedEvent]:
    with engine.connect() as conn:
        read_artifact(conn, sha256)
        rows = conn.execute(select(artifact_audit).where(artifact_audit.c.sha256 == sha256))
        results = []
        for row in rows:
            if not hmac.compare_digest(signature(row.event, key), row.signature):
                raise HTTPException(409, "Audit signature verification failed")
            event = AuditEvent.model_validate(row.event)
            if event.id != row.id or event.sha256 != sha256:
                raise HTTPException(409, "Audit record identity mismatch")
            results.append(VerifiedEvent(event=event, verified=True))
    return sorted(results, key=lambda item: (item.event.occurred_at, item.event.id))


def verify_file(path: Path, expected: str) -> bool:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return hmac.compare_digest(digest, expected)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    if not verify_file(args.file, args.sha256):
        parser.exit(1, "Model digest mismatch.\n")
    print("Model digest verified.")


if __name__ == "__main__":
    main()
