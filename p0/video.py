"""Bounded video decoding and advisory moderation timelines."""

import asyncio
import base64
import html
import json
import math
import re
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image
from pydantic import BaseModel, ValidationError

from audio import (
    AudioAssessment,
    Finding,
    JobId,
    Queue,
    Submission,
    moderate_transcript,
    moderate_window,
    normalize_pcm,
    run_media_command,
    speech_command,
    transcribe,
)
from config import Settings
from core import TextClassifier
from image_inference import ImageScorer
from inference import Inference, InferenceUnavailable
from jobs import Claim, JobConflict, JobQueue, process_queue
from media import MAX_BYTES, MAX_PIXELS, MediaRequest, image_size, media_slot, video_container

MAX_DURATION = 60
MAX_FRAMES = 12
SIZE = 224
FRAME_BYTES = SIZE * SIZE * 3
MAX_SUBTITLE_BYTES = 65536
MAX_CUES = 40
TIMECODE = re.compile(r"(?:(\d{2}):)?([0-5]\d):([0-5]\d)\.(\d{3})")
router = APIRouter(prefix="/v1/media/video/jobs")

Coverage = Literal["sampled", "analyzed", "heuristics", "no_speech", "empty", "absent", "unavailable"]


class FrameFinding(BaseModel):
    timestamp: float
    scores: dict[str, float]


class VideoAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    duration_seconds: float
    frame_interval_seconds: int
    coverage: dict[str, Coverage]
    frames: list[FrameFinding]
    audio_tracks: int
    subtitle_tracks: int
    audio: AudioAssessment | None
    subtitles: list[Finding]
    scores: dict[str, float]
    signals: list[str]
    image_model_sha256: str | None = None
    subtitle_model_version: str | None = None
    subtitle_model_sha256: str | None = None


class VideoJob(Submission):
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    attempts: int
    result: VideoAssessment | None


@router.post("", response_model=Submission, status_code=202, dependencies=[Depends(media_slot)])
def submit_video(body: MediaRequest, request: Request, queue: Queue) -> Submission:
    if not getattr(request.app.state, "video_available", False):
        raise HTTPException(503, "Video processing unavailable")
    data = body.decoded()
    video_container(data)
    return Submission(id=queue.submit(base64.b64encode(data).decode("ascii"), "video",
                                      actor=getattr(request.state, "principal", None)))


@router.get("/{ident}", response_model=VideoJob)
def video_status(ident: JobId, queue: Queue) -> VideoJob:
    row = queue.status(ident, "video")
    if row is None:
        raise HTTPException(404, "Job not found")
    return VideoJob.model_validate(row)


@router.post("/{ident}/{action}", status_code=204, response_class=Response)
def change_video(ident: JobId, action: Literal["cancel", "retry"], queue: Queue) -> Response:
    try:
        found = queue.change(ident, action, "video")
    except JobConflict:
        raise HTTPException(409, "Job state does not allow this operation") from None
    if not found:
        raise HTTPException(404, "Job not found")
    return Response(status_code=204)


@dataclass(frozen=True)
class VideoInput:
    options: list[str]
    duration: float
    audio_count: int
    subtitle_codec: str | None
    subtitle_count: int


class InactiveClaim(Exception):
    pass


def timecode(value: str) -> float:
    match = TIMECODE.fullmatch(value)
    if match is None:
        raise ValueError("Malformed subtitle timecode")
    hours, minutes, seconds, milliseconds = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(milliseconds) / 1000


def subtitle_cues(data: bytes, duration: float) -> list[tuple[float, float, str]]:
    if len(data) >= MAX_SUBTITLE_BYTES:
        raise ValueError("Subtitle extraction limit reached")
    vtt = data.decode("utf-8").replace("\r\n", "\n")
    header, *blocks = re.split(r"\n[ \t]*\n", vtt.strip())
    if header != "WEBVTT":
        raise ValueError("Unsupported subtitle output")
    cues: list[tuple[float, float, str]] = []
    for block in blocks:
        lines = block.splitlines()
        index = next((i for i, line in enumerate(lines[:2]) if " --> " in line), None)
        if index is None:
            raise ValueError("Missing cue timecode")
        start, end = lines[index].split(" --> ", 1)
        cue_start, cue_end = timecode(start), timecode(end.split()[0])
        text = html.unescape(re.sub(r"<[^>\n]{1,128}>", "", "\n".join(lines[index + 1:]))).strip()
        if not 0 <= cue_start < cue_end <= duration + 0.1 or len(text) > 4096 or len(cues) >= MAX_CUES:
            raise ValueError("Subtitle analysis limit exceeded")
        if text:
            cues.append((cue_start, cue_end, text))
    return cues


async def probe_video(
    ffprobe: str, data: bytes, path: Path, run: Callable[[list[str]], Awaitable[bytes]],
) -> tuple[VideoInput, int]:
    if len(data) > MAX_BYTES:
        raise ValueError("Video size exceeded")
    container = video_container(data)
    path.write_bytes(data)
    options = [
        "-v", "error", "-max_alloc", "33554432", "-protocol_whitelist", "file",
        "-probesize", str(MAX_BYTES), "-analyzeduration", "2000000",
        "-max_streams", "16", "-f", container,
    ]
    if container == "mov":
        options.extend(["-enable_drefs", "0"])
    output = await run([
        ffprobe, *options, "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height:stream_disposition=attached_pic",
        "-of", "json", str(path),
    ])
    probe = json.loads(output)
    duration = float(probe["format"]["duration"])
    if not 0 < duration <= MAX_DURATION:
        raise ValueError("Video duration limit exceeded")
    stream = next(s for s in probe["streams"] if s["codec_type"] == "video" and not s["disposition"]["attached_pic"])
    image_size(int(stream["width"]), int(stream["height"]))
    # Use the same selected video stream for extraction and dimension checks.
    stream_index = probe["streams"].index(stream)
    subtitles = [s["codec_name"] for s in probe["streams"] if s["codec_type"] == "subtitle"]
    audio_count = sum(s["codec_type"] == "audio" for s in probe["streams"])
    return VideoInput(
        [*options, "-threads", "1", "-max_pixels", str(MAX_PIXELS), "-i", str(path), "-map_metadata", "-1", "-t", str(duration)],
        duration, audio_count, subtitles[0] if subtitles else None, len(subtitles),
    ), stream_index


def frame_scores(raw: bytes, scorer: ImageScorer) -> list[dict[str, float]]:
    if not raw or len(raw) % FRAME_BYTES or len(raw) > MAX_FRAMES * FRAME_BYTES:
        raise ValueError("Invalid video frames")
    scores = []
    for offset in range(0, len(raw), FRAME_BYTES):
        with Image.frombytes("RGB", (SIZE, SIZE), raw[offset:offset + FRAME_BYTES]) as image:
            scores.append(scorer(image))
    return scores


def aggregate(
    findings: list[tuple[str, dict[str, float], list[str]]],
) -> tuple[dict[str, float], list[str]]:
    scores: dict[str, float] = {}
    signals = set()
    for modality, values, flags in findings:
        for label, score in values.items():
            key = f"{modality}.{label}"
            scores[key] = max(scores.get(key, 0), score)
        signals.update(flags)
    return scores, sorted(signals)


async def run_video_worker(
    queue: JobQueue, inference: Inference, stop: asyncio.Event, settings: Settings,
    routes: dict[str, TextClassifier], scorer: ImageScorer | None, speech_available: bool,
    ffmpeg: str, ffprobe: str,
) -> None:
    async def process(claim: Claim) -> dict | None:
        async def run(command: list[str]) -> bytes:
            result = await run_media_command(command, b"", queue, claim, stop)
            if result is None:
                raise InactiveClaim
            return result

        try:
            async with asyncio.timeout(settings.video_timeout):
                with tempfile.TemporaryDirectory(prefix="kavach-video-") as scratch:
                    data = base64.b64decode(claim.text, validate=True)
                    directory = Path(scratch)
                    media, index = await probe_video(ffprobe, data, directory / "input", run)
                    prefix = [ffmpeg, "-nostdin", "-filter_threads", "1", *media.options]
                    interval = max(settings.video_sample_seconds, math.ceil(media.duration / MAX_FRAMES))
                    coverage: dict[str, Coverage] = {
                        "frames": "unavailable",
                        "audio": "unavailable" if media.audio_count else "absent",
                        "subtitles": "unavailable" if media.subtitle_count else "absent",
                    }
                    frames: list[FrameFinding] = []
                    if scorer is not None:
                        try:
                            raw = await run([
                                *prefix, "-map", f"0:{index}", "-vf",
                                f"fps=1/{interval}:start_time=0:round=up,"
                                f"scale={SIZE}:{SIZE}:force_original_aspect_ratio=decrease,"
                                f"pad={SIZE}:{SIZE}:(ow-iw)/2:(oh-ih)/2",
                                "-frames:v", str(MAX_FRAMES), "-pix_fmt", "rgb24",
                                "-threads", "1", "-f", "rawvideo", "pipe:1",
                            ])
                            scores = await inference.dispatch(lambda: frame_scores(raw, scorer))
                            frames = [FrameFinding(timestamp=i * interval, scores=value)
                                      for i, value in enumerate(scores) if i * interval < media.duration]
                            if frames:
                                coverage["frames"] = "sampled"
                        except (OSError, RuntimeError, ValueError, InferenceUnavailable):
                            pass
                    audio = None
                    if media.audio_count and speech_available:
                        try:
                            wav = directory / "audio.wav"
                            await run([
                                *prefix, "-map", "0:a:0", "-af", "aresample=16000:async=1:first_pts=0",
                                "-ac", "1", "-c:a", "pcm_s16le", "-fs", str(MAX_BYTES), str(wav),
                            ])
                            pcm, duration = normalize_pcm(wav.read_bytes())
                            transcript = await transcribe(speech_command(settings), pcm, queue, claim, stop)
                            if transcript is None:
                                raise InactiveClaim
                            audio = await moderate_transcript(
                                transcript, duration, queue, claim, stop, inference, routes, settings,
                            )
                            if audio is None:
                                raise InactiveClaim
                            coverage["audio"] = "no_speech" if audio.coverage == "no_speech" else "analyzed"
                        except (OSError, ValueError, HTTPException, ValidationError):
                            pass
                    subtitles: list[Finding] = []
                    if media.subtitle_codec in {"subrip", "mov_text", "webvtt"}:
                        try:
                            captions = directory / "captions.vtt"
                            await run([
                                *prefix, "-map", "0:s:0", "-f", "webvtt",
                                "-fs", str(MAX_SUBTITLE_BYTES), str(captions),
                            ])
                            for start, end, text in subtitle_cues(captions.read_bytes(), media.duration):
                                if stop.is_set() or not await asyncio.to_thread(queue.active, claim):
                                    raise InactiveClaim
                                assessment = await moderate_window(text, start, end, inference, inference.classifier)
                                subtitles.append(assessment)
                            if not subtitles:
                                coverage["subtitles"] = "empty"
                            elif all(cue.coverage == "classifier" for cue in subtitles):
                                coverage["subtitles"] = "analyzed"
                            else:
                                coverage["subtitles"] = "heuristics"
                        except (OSError, ValueError):
                            subtitles = []
                    findings: list[tuple[str, dict[str, float], list[str]]] = [
                        ("image", frame.scores, []) for frame in frames
                    ]
                    findings.extend(("subtitle", cue.moderation["scores"], cue.moderation["signals"])
                                    for cue in subtitles)
                    if audio:
                        findings.extend(("speech", cue.moderation["scores"], cue.moderation["signals"])
                                        for cue in audio.findings)
                    scores_by_source, signals = aggregate(findings)
                    subtitle_scored = any(cue.moderation["scores"] for cue in subtitles)
                    return VideoAssessment(
                        duration_seconds=media.duration, frame_interval_seconds=interval, coverage=coverage,
                        frames=frames, audio_tracks=media.audio_count, subtitle_tracks=media.subtitle_count,
                        audio=audio, subtitles=subtitles, scores=scores_by_source, signals=signals,
                        image_model_sha256=settings.image_model_sha256 if frames else None,
                        subtitle_model_version=settings.model_version if subtitle_scored else None,
                        subtitle_model_sha256=settings.model_sha256 if subtitle_scored else None,
                    ).model_dump(mode="json")
        except InactiveClaim:
            return None

    await process_queue(queue, stop, "video", process)
