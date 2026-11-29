"""Bounded local media intake for advisory review."""
import base64
import binascii
import io
import json
import shutil
import subprocess
import wave
from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field

from image_inference import ImageScorer
from inference import Inference, InferenceUnavailable

CAPACITY = BoundedSemaphore(2)


def media_slot() -> Iterator[None]:
    if not CAPACITY.acquire(blocking=False):
        raise HTTPException(429, "Media processing capacity unavailable")
    try:
        yield
    finally:
        CAPACITY.release()


router = APIRouter(prefix="/v1/media", dependencies=[Depends(media_slot)])
MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 8_000_000
MAX_AUDIO_SECONDS = 300


class MediaRequest(BaseModel):
    data: str = Field(min_length=4, max_length=4 * ((MAX_BYTES + 2) // 3))

    def decoded(self) -> bytes:
        try:
            result = base64.b64decode(self.data, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Invalid media encoding") from None
        if len(result) > MAX_BYTES:
            raise HTTPException(413, "Media limit exceeded")
        return result


class MediaAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    coverage: Literal["structure", "unavailable"] = "structure"
    metadata: dict[str, str | int | float] = Field(default_factory=dict)


def image_size(width: int, height: int) -> None:
    if not (0 < width * height <= MAX_PIXELS and width <= 8192 and height <= 8192):
        raise HTTPException(413, "Image dimension limit exceeded")


@contextmanager
def open_image(data: bytes) -> Iterator[Image.Image]:
    try:
        image = Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"])
    except Image.DecompressionBombError:
        raise HTTPException(413, "Image dimension limit exceeded") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(422, "Unsupported or malformed image") from None
    with image:
        try:
            image_size(image.width, image.height)
            if getattr(image, "is_animated", False):
                raise HTTPException(422, "Animated images require video intake")
            image.load()
        except Image.DecompressionBombError:
            raise HTTPException(413, "Image dimension limit exceeded") from None
        except (OSError, ValueError, SyntaxError):
            raise HTTPException(422, "Unsupported or malformed image") from None
        yield image


@router.post("/image", response_model=MediaAssessment)
def inspect_image(body: MediaRequest) -> MediaAssessment:
    with open_image(body.decoded()) as image:
        return MediaAssessment(metadata={
            "format": image.format or "unknown", "width": image.width, "height": image.height,
        })


class ImageModerationAssessment(BaseModel):
    decision: Literal["REVIEW"] = "REVIEW"
    coverage: Literal["classifier", "unavailable"] = "unavailable"
    scores: dict[str, float] = Field(default_factory=dict)
    reason: str


@router.post("/image/moderate", response_model=ImageModerationAssessment)
async def moderate_image(body: MediaRequest, request: Request) -> ImageModerationAssessment:
    scorer: ImageScorer | None = getattr(request.app.state, "image_scorer", None)
    inference: Inference | None = getattr(request.app.state, "inference", None)
    if scorer is None or inference is None:
        return ImageModerationAssessment(reason="No image model available")

    def classify() -> ImageModerationAssessment:
        with open_image(body.decoded()) as image:
            try:
                scores = scorer(image)
            except Exception:
                return ImageModerationAssessment(reason="Image inference unavailable")
        return ImageModerationAssessment(
            coverage="classifier", scores=scores, reason="Image model validation required",
        )

    try:
        return await inference.dispatch(classify)
    except InferenceUnavailable as exc:
        return ImageModerationAssessment(reason=str(exc))


@router.post("/audio", response_model=MediaAssessment)
def inspect_audio(body: MediaRequest) -> MediaAssessment:
    return MediaAssessment(metadata=inspect_pcm(body.decoded()))


def inspect_pcm(data: bytes) -> dict[str, str | int | float]:
    try:
        with wave.open(io.BytesIO(data), "rb") as audio:
            frames, rate, channels = audio.getnframes(), audio.getframerate(), audio.getnchannels()
            width = audio.getsampwidth()
            if not (8_000 <= rate <= 96_000 and channels in {1, 2} and width in {1, 2, 3, 4}):
                raise HTTPException(422, "Unsupported PCM audio parameters")
            if not (0 < frames <= rate * MAX_AUDIO_SECONDS):
                raise HTTPException(413, "Audio duration limit exceeded")
            if len(audio.readframes(frames)) != frames * width * channels:
                raise HTTPException(422, "Truncated PCM audio data")
            return {
                "format": "wav", "duration_seconds": frames / rate, "channels": channels,
                "sample_rate_hz": rate,
            }
    except (wave.Error, EOFError, ValueError):
        raise HTTPException(422, "Unsupported or malformed PCM WAV") from None


@router.post("/video", response_model=MediaAssessment)
def inspect_video(body: MediaRequest) -> MediaAssessment:
    data = body.decoded()
    container = video_container(data)
    executable = shutil.which("ffprobe")
    if executable is None:
        return MediaAssessment(coverage="unavailable")
    try:
        probe = subprocess.run(
            [executable, "-v", "error", "-protocol_whitelist", "pipe", "-f", container,
             "-probesize", str(MAX_BYTES), "-analyzeduration", "2000000",
             "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "json", "-i", "pipe:0"],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=True,
        )
        metadata = json.loads(probe.stdout)["streams"][0]
        width, height = int(metadata["width"]), int(metadata["height"])
        image_size(width, height)
        return MediaAssessment(metadata={"format": container, "width": width, "height": height})
    except (subprocess.TimeoutExpired, OSError):
        return MediaAssessment(coverage="unavailable")
    except (subprocess.CalledProcessError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(422, "Unsupported or malformed video") from None


def video_container(data: bytes) -> str:
    if data[4:8] == b"ftyp":
        return "mov"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "matroska"
    raise HTTPException(422, "Unsupported video container")
