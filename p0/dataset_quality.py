"""Offline annotation diagnostics and versioned human correction proposals."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path
from statistics import quantiles
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from mlflow_export import read_json

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Reference = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")]
Probability = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Feature = Annotated[float, Field(strict=True, ge=-1e9, le=1e9, allow_inf_nan=False)]
MIN_PER_LABEL = 20
MAX_SUGGESTIONS = 500


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Reference
    split: Literal["review", "held_out"]
    fold: int = Field(strict=True, ge=0, le=19)
    label: StrictBool
    positive_probability: Probability
    content_digest: Digest | None = None
    features: list[Feature] = Field(default_factory=list, max_length=8)


class QualityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    dataset_sha256: Digest
    model_revision: Reference
    prediction_manifest_sha256: Digest
    prediction_method: Literal["out_of_fold"]
    rows: list[Observation] = Field(min_length=40, max_length=20000)

    @model_validator(mode="after")
    def distinct_rows(self) -> "QualityInput":
        if len({row.id for row in self.rows}) != len(self.rows):
            raise ValueError("Duplicate row references")
        return self


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Reference
    action: Literal["accept", "reject"]


class AnnotationReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    audit_sha256: Digest
    reviewer: Reference
    decisions: list[ReviewDecision] = Field(min_length=1, max_length=MAX_SUGGESTIONS)


def fingerprint(data: dict) -> str:
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def feature_outliers(rows: list[Observation]) -> list[dict]:
    dimensions = {len(row.features) for row in rows}
    if len(dimensions) != 1:
        raise ValueError("Inconsistent review feature dimensions")
    if dimensions == {0}:
        return []
    issues: list[dict] = []
    for column, values in enumerate(zip(*(row.features for row in rows), strict=True)):
        lower, _, upper = quantiles(values, n=4, method="inclusive")
        spread = upper - lower
        if spread:
            issues.extend({"id": row.id, "feature_index": column}
                          for row, value in zip(rows, values, strict=True)
                          if value < lower - 3 * spread or value > upper + 3 * spread)
    return issues


def inspect_quality(source: QualityInput) -> dict:
    rows = [row for row in source.rows if row.split == "review"]
    counts = Counter(row.label for row in rows)
    if len({row.fold for row in rows}) < 2 or min(counts[True], counts[False]) < MIN_PER_LABEL:
        raise ValueError("Review rows require two folds and at least 20 examples of each label")
    duplicates: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if row.content_digest:
            duplicates[row.content_digest].append(row.id)
    duplicate_groups = [references for references in duplicates.values() if len(references) > 1]
    outliers = feature_outliers(rows)

    import numpy as np
    from cleanlab.filter import find_label_issues

    indices = find_label_issues(
        labels=np.array([int(row.label) for row in rows]),
        pred_probs=np.array([(1 - row.positive_probability, row.positive_probability) for row in rows]),
        return_indices_ranked_by="self_confidence", n_jobs=1,
    )
    candidates = [
        {"id": row.id, "observed_label": row.label, "proposed_label": not row.label}
        for row in (rows[int(index)] for index in indices[:MAX_SUGGESTIONS])
    ]
    report = {
        "version": 1, "backend": "cleanlab", "backend_version": version("cleanlab"),
        "dataset_sha256": source.dataset_sha256, "model_revision": source.model_revision,
        "prediction_manifest_sha256": source.prediction_manifest_sha256,
        "prediction_method": source.prediction_method, "review_rows": len(rows),
        "held_out_rows_excluded": len(source.rows) - len(rows),
        "label_issue_count": len(indices), "candidates": candidates,
        "duplicate_group_count": len(duplicate_groups), "duplicate_groups": duplicate_groups[:MAX_SUGGESTIONS],
        "outlier_count": len(outliers), "outliers": outliers[:MAX_SUGGESTIONS],
    }
    return {**report, "audit_sha256": fingerprint(report)}


def build_proposal(audit: dict, review: AnnotationReview) -> dict:
    if review.audit_sha256 != audit["audit_sha256"]:
        raise ValueError("Review targets a different audit")
    candidates = {row["id"]: row for row in audit["candidates"]}
    decisions = {decision.id: decision.action for decision in review.decisions}
    if len(decisions) != len(review.decisions) or not decisions.keys() <= candidates.keys():
        raise ValueError("Review must reference distinct candidates")
    proposal = {
        "version": 1, "parent_audit_sha256": review.audit_sha256,
        "dataset_sha256": audit["dataset_sha256"], "reviewer": review.reviewer,
        "decisions": [decision.model_dump() for decision in review.decisions],
        "proposed_corrections": [candidates[ident] for ident, action in decisions.items() if action == "accept"],
    }
    return {**proposal, "proposal_sha256": fingerprint(proposal)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--review", type=Path, help="Optional annotation review for this exact audit")
    args = parser.parse_args()
    try:
        audit = inspect_quality(QualityInput.model_validate(read_json(args.observations)))
        output = build_proposal(audit, AnnotationReview.model_validate(read_json(args.review))) if args.review else audit
        document = json.dumps(output, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8") as target:
            target.write(document)
    except (ValueError, OSError, ImportError):
        parser.exit(2, "Quality input, runtime or output unavailable. Use a new output file.\n")


if __name__ == "__main__":
    main()
