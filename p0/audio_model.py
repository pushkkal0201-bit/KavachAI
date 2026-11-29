"""Pinned local speech model metadata and bounded worker output contracts."""

import hashlib
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from artifacts import verify_file

MAX_SEGMENTS = 40
MAX_SEGMENT_TEXT = 1024
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Revision = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
REQUIRED = {"config.json", "model.bin", "tokenizer.json"}
VOCABULARIES = {"vocabulary.txt", "vocabulary.json", "shared_vocabulary.json"}
MAX_MODEL_BYTES = 512 * 1024 * 1024


class AudioModelManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Revision
    files: dict[str, Digest]

    @model_validator(mode="after")
    def validate_files(self) -> "AudioModelManifest":
        names = self.files.keys()
        if not REQUIRED <= names or len(names & VOCABULARIES) != 1:
            raise ValueError("Incomplete speech model manifest")
        if names - REQUIRED - VOCABULARIES - {"preprocessor_config.json"}:
            raise ValueError("Unsupported speech model file")
        return self

    @classmethod
    def load(cls, path: Path) -> "AudioModelManifest":
        with path.open("rb") as source:
            return cls.model_validate_json(source.read(8193))

    @property
    def digest(self) -> str:
        canonical = self.model_copy(update={"files": dict(sorted(self.files.items()))})
        return hashlib.sha256(canonical.model_dump_json().encode()).hexdigest()

    def verify(self, directory: Path) -> None:
        if {file.name for file in directory.iterdir()} != self.files.keys():
            raise ValueError("Unexpected speech model directory contents")
        paths = [directory / name for name in self.files]
        if any(not path.is_file() for path in paths):
            raise ValueError("Invalid speech model file")
        if sum(path.stat().st_size for path in paths) > MAX_MODEL_BYTES:
            raise ValueError("Speech model exceeds size budget")
        if any(not verify_file(path, self.files[path.name]) for path in paths):
            raise ValueError("Speech model artifact digest mismatch")


class Segment(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=MAX_SEGMENT_TEXT)

    @model_validator(mode="after")
    def time_range(self) -> "Segment":
        if self.start >= self.end:
            raise ValueError("Invalid segment interval")
        return self


class Transcript(BaseModel):
    revision: Revision
    manifest_digest: Digest
    language: str | None = Field(pattern=r"^[a-z]{2,3}$")
    language_confidence: float | None = Field(ge=0, le=1, allow_inf_nan=False)
    segments: list[Segment] = Field(max_length=MAX_SEGMENTS)
