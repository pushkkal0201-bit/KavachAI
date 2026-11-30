"""Durable speech transcription and timestamped advisory moderation."""

import asyncio
import base64
import io
import subprocess
import sys
import wave
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from audio_model import Transcript
from config import Settings
from core import ModerationResult, TextClassifier
from inference import Inference, InferenceUnavailable
from jobs import Claim, JobConflict, JobQueue, process_queue
from media import MediaRequest, inspect_pcm, media_slot

MAX_SPEECH_SECONDS = 60

router = APIRouter(prefix="/v1/media/audio/jobs")


class Finding(BaseModel):
    start: float
    end: float
    moderation: ModerationResult
    coverage: Literal["classifier", "heuristics"]


class AudioAssessment(Transcript):
    decision: Literal["REVIEW"] = "REVIEW"
    coverage: Literal["speech", "no_speech"]
    duration_seconds: float
    findings: list[Finding]
    text_model_version: str | None = None
    text_model_sha256: str | None = None


class Submission(BaseModel):
    id: str


class AudioJob(Submission):
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    attempts: int
    result: AudioAssessment | None


JobId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


def normalize_pcm(data: bytes) -> tuple[bytes, float]:
    duration = float(inspect_pcm(data)["duration_seconds"])
    if duration > MAX_SPEECH_SECONDS:
        raise HTTPException(413, "Speech processing duration limit exceeded")
    clean = io.BytesIO()
    with wave.open(io.BytesIO(data), "rb") as source, wave.open(clean, "wb") as sink:
        sink.setparams(source.getparams())
        sink.writeframes(source.readframes(source.getnframes()))
    return clean.getvalue(), duration


def audio_queue(request: Request) -> JobQueue:
    queue: JobQueue | None = getattr(request.app.state, "queue", None)
    if queue is None:
        raise HTTPException(503, "Job queue unavailable")
    return queue


Queue = Annotated[JobQueue, Depends(audio_queue)]


@router.post("", response_model=Submission, status_code=202, dependencies=[Depends(media_slot)])
def submit_audio(body: MediaRequest, request: Request, queue: Queue) -> Submission:
    if not getattr(request.app.state, "audio_available", False):
        raise HTTPException(503, "Speech recognition unavailable")
    data, _ = normalize_pcm(body.decoded())
    return Submission(id=queue.submit(base64.b64encode(data).decode("ascii"), "audio",
                                      actor=getattr(request.state, "principal", None)))


@router.get("/{ident}", response_model=AudioJob)
def audio_status(ident: JobId, queue: Queue) -> AudioJob:
    row = queue.status(ident, "audio")
    if row is None:
        raise HTTPException(404, "Job not found")
    return AudioJob.model_validate(row)


@router.post("/{ident}/{action}", status_code=204, response_class=Response)
def change_audio(ident: JobId, action: Literal["cancel", "retry"], queue: Queue) -> Response:
    try:
        found = queue.change(ident, action, "audio")
    except JobConflict:
        raise HTTPException(409, "Job state does not allow this operation") from None
    if not found:
        raise HTTPException(404, "Job not found")
    return Response(status_code=204)


async def run_media_command(
    command: list[str], data: bytes, queue: JobQueue, claim: Claim, stop: asyncio.Event,
) -> bytes | None:
    # communicate runs off the event loop, including on Windows selector loops.
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        communication = asyncio.create_task(asyncio.to_thread(child.communicate, data))
        try:
            while not communication.done():
                if stop.is_set() or not await asyncio.to_thread(queue.active, claim):
                    return None
                await asyncio.wait({communication}, timeout=0.2)
            output, _ = communication.result()
            if child.returncode != 0:
                raise ValueError("Media command failed")
            return output
        finally:
            if child.poll() is None:
                child.kill()
            await asyncio.shield(communication)


async def transcribe(
    command: list[str], data: bytes, queue: JobQueue, claim: Claim, stop: asyncio.Event,
) -> Transcript | None:
    output = await run_media_command(command, data, queue, claim, stop)
    return Transcript.model_validate_json(output) if output is not None else None


def speech_command(settings: Settings) -> list[str]:
    return [
        sys.executable, str(Path(__file__).with_name("audio_worker.py")),
        str(settings.audio_model_path), str(settings.audio_model_manifest), str(settings.audio_cpu_threads),
    ]


async def moderate_transcript(
    transcript: Transcript, duration: float, queue: JobQueue, claim: Claim,
    stop: asyncio.Event, inference: Inference, routes: dict[str, TextClassifier], settings: Settings,
) -> AudioAssessment | None:
    findings = []
    classifier = routes.get(transcript.language or "") or TextClassifier()
    for segment in transcript.segments:
        if segment.end > duration + 0.1:
            raise ValueError("Transcript exceeds audio duration")
        if stop.is_set() or not await asyncio.to_thread(queue.active, claim):
            return None
        findings.append(await moderate_window(
            segment.text, segment.start, segment.end, inference, classifier,
        ))
    primary_scored = classifier is inference.classifier and any(finding.moderation["scores"] for finding in findings)
    return AudioAssessment(
        **transcript.model_dump(), findings=findings,
        duration_seconds=duration, coverage="speech" if findings else "no_speech",
        text_model_version=settings.model_version if primary_scored else None,
        text_model_sha256=settings.model_sha256 if primary_scored else None,
    )


async def moderate_window(
    text: str, start: float, end: float, inference: Inference, classifier: TextClassifier,
) -> Finding:
    try:
        result = await inference.dispatch(lambda: classifier.classify(text))
    except InferenceUnavailable as exc:
        result = TextClassifier.review(text, str(exc))
    result["decision"] = "REVIEW"
    return Finding(
        start=start, end=end, moderation=result,
        coverage="classifier" if result["scores"] else "heuristics",
    )


async def run_audio_worker(
    queue: JobQueue, inference: Inference, stop: asyncio.Event,
    settings: Settings, routes: dict[str, TextClassifier],
) -> None:
    command = speech_command(settings)

    async def process(claim: Claim) -> dict | None:
        async with asyncio.timeout(settings.audio_timeout):
            data, duration = normalize_pcm(base64.b64decode(claim.text, validate=True))
            transcript = await transcribe(command, data, queue, claim, stop)
            if transcript is None:
                return None
            assessment = await moderate_transcript(
                transcript, duration, queue, claim, stop, inference, routes, settings,
            )
            return assessment.model_dump(mode="json") if assessment else None

    await process_queue(queue, stop, "audio", process)
