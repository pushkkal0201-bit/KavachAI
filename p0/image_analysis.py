"""Image evidence, local OCR and durable duplicate-aware review."""

import asyncio
import io
import os
import shutil
import subprocess
from dataclasses import dataclass
from time import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from config import Settings
from core import ModerationResult
from image_inference import ImageScorer
from inference import Inference, InferenceUnavailable
from media import MediaRequest, media_slot, open_image
from reviews import Database, ReviewSubmission, create_review
from storage import image_observations, service_metadata

router = APIRouter(prefix="/v1/media/image")
OCR_SIDE = 1600
OCR_TEXT_LIMIT = 4096
DUPLICATE_WINDOW = 1000
ObservationId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


class ImageMetadata(BaseModel):
    width: int
    height: int
    format: str
    mode: str
    has_exif: bool
    has_icc_profile: bool


class ImageEvidence(BaseModel):
    metadata: ImageMetadata
    perceptual_hash: str
    classifier_coverage: Literal["classifier", "unavailable"]
    scores: dict[str, float]
    top_label: str | None
    top_score: float | None
    model_sha256: str | None
    ocr_coverage: Literal["moderated", "heuristics", "empty", "truncated", "unavailable"]
    ocr_characters: int
    ocr_moderation: ModerationResult | None


class DuplicateMatch(BaseModel):
    id: ObservationId
    distance: int


class ImageReport(ImageEvidence):
    id: ObservationId
    review_id: str
    created_at: float
    decision: Literal["REVIEW"] = "REVIEW"
    duplicate: DuplicateMatch | None


class BatchImages(BaseModel):
    items: list[MediaRequest] = Field(min_length=1, max_length=8)


@dataclass(frozen=True)
class PreparedImage:
    metadata: ImageMetadata
    fingerprint: str
    ocr_input: bytes
    original: bytes


def prepare(data: bytes) -> PreparedImage:
    with open_image(data) as image:
        metadata = ImageMetadata(
            width=image.width, height=image.height, format=image.format or "unknown", mode=image.mode,
            has_exif=bool(image.info.get("exif")), has_icc_profile=bool(image.info.get("icc_profile")),
        )
        with ImageOps.exif_transpose(image) as oriented, oriented.convert("L") as gray:
            with gray.resize((9, 8), Image.Resampling.LANCZOS) as thumb:
                pixels = thumb.tobytes()
            fingerprint = 0
            for row in range(8):
                for col in range(8):
                    index = row * 9 + col
                    fingerprint = (fingerprint << 1) | int(pixels[index] > pixels[index + 1])
            gray.thumbnail((OCR_SIDE, OCR_SIDE), Image.Resampling.LANCZOS)
            gray.info.clear()
            with io.BytesIO() as buffer:
                gray.save(buffer, "PNG")
                return PreparedImage(metadata, f"{fingerprint:016x}", buffer.getvalue(), data)


def recognize(executable: str, png: bytes, language: str) -> str | None:
    try:
        completed = subprocess.run(
            [executable, "stdin", "stdout", "-l", language, "--psm", "6"],
            input=png, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=3,
            env=dict(os.environ, OMP_THREAD_LIMIT="1"),
        )
        return completed.stdout.decode("utf-8").strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


async def analyze(prepared: PreparedImage, request: Request, settings: Settings) -> ImageEvidence:
    inference: Inference = request.app.state.inference
    scorer: ImageScorer | None = request.app.state.image_scorer
    scores: dict[str, float] = {}
    if scorer is not None:
        def classify() -> dict[str, float]:
            with open_image(prepared.original) as image:
                return scorer(image)

        try:
            scores = await inference.dispatch(classify)
        except Exception:
            pass
    binary = shutil.which("tesseract")
    coverage: Literal["moderated", "heuristics", "empty", "truncated", "unavailable"] = "unavailable"
    ocr_result = None
    characters = 0
    if binary is not None:
        try:
            recognized = await inference.dispatch(lambda: recognize(binary, prepared.ocr_input, settings.image_ocr_language))
        except InferenceUnavailable:
            recognized = None
        if recognized == "":
            coverage = "empty"
        elif recognized:
            characters = len(recognized)
            ocr_result = await inference.classify(recognized[:OCR_TEXT_LIMIT], use_cache=False)
            ocr_result["decision"] = "REVIEW"
            coverage = "moderated" if ocr_result["scores"] else "heuristics"
            if characters > OCR_TEXT_LIMIT:
                coverage = "truncated"
    top = max(scores, key=scores.__getitem__) if scores else None
    return ImageEvidence(
        metadata=prepared.metadata, perceptual_hash=prepared.fingerprint,
        classifier_coverage="classifier" if scores else "unavailable",
        scores=scores, top_label=top, top_score=scores[top] if top else None,
        model_sha256=settings.image_model_sha256 if scores else None,
        ocr_coverage=coverage, ocr_characters=characters, ocr_moderation=ocr_result,
    )


def store(engine: Database, batch: list[ImageEvidence], maximum_distance: int) -> list[ImageReport]:
    reports = []
    with engine.begin() as conn:
        conn.execute(update(service_metadata).where(
            service_metadata.c.key == "image_observations_lock",
        ).values(value="1"))
        recent = [(ident, fingerprint) for ident, fingerprint in conn.execute(
            select(image_observations.c.id, image_observations.c.perceptual_hash)
            .order_by(image_observations.c.created_at.desc(), image_observations.c.id.desc())
            .limit(DUPLICATE_WINDOW),
        )]
        for evidence in batch:
            value = int(evidence.perceptual_hash, 16)
            candidates = (((value ^ int(fingerprint, 16)).bit_count(), ident) for ident, fingerprint in recent)
            distance, match = min(candidates, default=(65, ""), key=lambda candidate: candidate[0])
            duplicate = DuplicateMatch(id=match, distance=distance) if distance <= maximum_distance else None
            ident = uuid4()
            review = create_review(ReviewSubmission(content_ref=ident, category="moderation"), conn)
            report = ImageReport(
                **evidence.model_dump(), id=ident.hex, review_id=review.id, duplicate=duplicate, created_at=time(),
            )
            conn.execute(image_observations.insert().values(
                id=report.id, created_at=report.created_at, perceptual_hash=report.perceptual_hash,
                report=report.model_dump(mode="json"),
            ))
            recent.insert(0, (report.id, report.perceptual_hash))
            reports.append(report)
    return reports


async def run_analysis(items: list[MediaRequest], request: Request, engine: Database) -> list[ImageReport]:
    settings: Settings = request.app.state.settings
    # Validate every image before persisting the batch, and process only one at a time per request.
    prepared = [await asyncio.to_thread(prepare, item.decoded()) for item in items]
    evidence = [await analyze(image, request, settings) for image in prepared]
    return await asyncio.to_thread(store, engine, evidence, settings.image_duplicate_distance)


@router.post("/analyze", status_code=201, dependencies=[Depends(media_slot)])
async def analyze_image(body: MediaRequest, request: Request, engine: Database) -> ImageReport:
    return (await run_analysis([body], request, engine))[0]


@router.post("/analyze/batch", status_code=201, dependencies=[Depends(media_slot)])
async def analyze_images(body: BatchImages, request: Request, engine: Database) -> list[ImageReport]:
    return await run_analysis(body.items, request, engine)


@router.get("/observations/{ident}")
def image_report(ident: ObservationId, engine: Database) -> ImageReport:
    with engine.connect() as conn:
        row = conn.scalar(select(image_observations.c.report).where(image_observations.c.id == ident))
    if row is None:
        raise HTTPException(404, "Image analysis not found")
    return ImageReport.model_validate(row)
