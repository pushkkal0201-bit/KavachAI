"""Local metadata-only dataset registration; no dataset content is copied."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from evaluation import Dataset

MAX_DATASET_BYTES = 128 * 1024 * 1024


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,128}$")
    source: HttpUrl
    license: str = Field(pattern=r"^[a-zA-Z0-9.+-]{1,128}$")
    license_url: HttpUrl
    dataset_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_reference: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,128}$")
    intended_use: Literal["moderation_evaluation"]

    @field_validator("source", "license_url")
    @classmethod
    def public_url(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https" or any((value.username, value.password, value.query, value.fragment)):
            raise ValueError("Use a credential-free HTTPS provenance URL")
        return value


def register_dataset(registry: Path, dataset_path: Path, provenance: Provenance) -> dict:
    with dataset_path.open("rb") as stream:
        raw = stream.read(MAX_DATASET_BYTES + 1)
    if len(raw) > MAX_DATASET_BYTES:
        raise ValueError("Dataset exceeds local registration size budget")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != provenance.dataset_sha256:
        raise ValueError("Dataset digest mismatch")
    try:
        dataset = Dataset.model_validate_json(raw)
    except ValueError:
        raise ValueError("Invalid dataset schema or split") from None
    if dataset.license != provenance.license:
        raise ValueError("Declared dataset license differs from provenance")
    if dataset.source.rstrip("/") != str(provenance.source).rstrip("/"):
        raise ValueError("Dataset source differs from provenance")
    if dataset.kind == "representative" and any(sample.language is None for sample in dataset.samples):
        raise ValueError("Representative datasets require explicit language annotations")
    record = {
        "provenance": provenance.model_dump(mode="json"), "version": dataset.version,
        "kind": dataset.kind, "categories": sorted(dataset.categories),
        "split_counts": {split: sum(row.split == split for row in dataset.samples) for split in ("validation", "test")},
        "languages": sorted({row.language for row in dataset.samples if row.language}),
        "license_review": "operator_declared", "production_approved": False,
    }
    serialized = json.dumps(record, sort_keys=True, separators=(",", ":"))
    with sqlite3.connect(registry) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS datasets (digest TEXT PRIMARY KEY, record TEXT NOT NULL)")
        connection.execute("INSERT OR IGNORE INTO datasets VALUES (?, ?)", (digest, serialized))
        stored = connection.execute("SELECT record FROM datasets WHERE digest = ?", (digest,)).fetchone()
        if stored is None or stored[0] != serialized:
            raise ValueError("Dataset digest already has different immutable provenance")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("provenance", type=Path)
    args = parser.parse_args()
    try:
        manifest = Provenance.model_validate_json(args.provenance.read_bytes())
        result = register_dataset(args.registry, args.dataset, manifest)
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(2, "Dataset registration failed; check provenance, schema and local storage.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
