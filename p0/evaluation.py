"""Offline, versioned text evaluation and candidate threshold calibration."""
import argparse
import hashlib
import json
import unicodedata
from collections.abc import Iterable
from itertools import groupby
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

from core import TextClassifier
from intelligence import probability

Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")]


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4096)
    split: Literal["validation", "test"]
    labels: dict[Label, StrictBool]
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    version: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=512)
    license: str = Field(min_length=1, max_length=128)
    kind: Literal["synthetic", "representative"]
    categories: list[Label] = Field(min_length=1, max_length=100)
    samples: list[Sample] = Field(min_length=2)

    @model_validator(mode="after")
    def check_samples(self) -> "Dataset":
        labels = set(self.categories)
        if len(labels) != len(self.categories):
            raise ValueError("Duplicate category")
        seen = set()
        for sample in self.samples:
            normalized = " ".join(unicodedata.normalize("NFKC", sample.text).casefold().split())
            if not normalized or normalized in seen or set(sample.labels) != labels:
                raise ValueError("Blank, duplicate or incompletely labeled sample")
            seen.add(normalized)
        if {sample.split for sample in self.samples} != {"validation", "test"}:
            raise ValueError("Both validation and test splits are required")
        return self


def load_dataset(path: Path) -> tuple[Dataset, str]:
    raw = path.read_bytes()
    try:
        dataset = Dataset.model_validate_json(raw)
    except ValidationError:
        raise ValueError("Dataset schema or split validation failed") from None
    return dataset, hashlib.sha256(raw).hexdigest()


def metrics(rows: list[tuple[float, bool]], threshold: float) -> dict[str, int | float | None]:
    tp = sum(actual and score >= threshold for score, actual in rows)
    fp = sum(not actual and score >= threshold for score, actual in rows)
    positives = sum(actual for _, actual in rows)
    return {
        "tp": tp, "fp": fp, "fn": positives - tp, "tn": len(rows) - positives - fp,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / positives if positives else None,
        "f1": 2 * tp / (2 * tp + fp + positives - tp) if tp + fp + positives else None,
    }


def ranking_metrics(rows: list[tuple[float, bool]]) -> dict[str, object]:
    positives = sum(actual for _, actual in rows)
    negatives = len(rows) - positives
    tp = fp = 0
    auroc = average_precision = 0.0
    for _, group in groupby(sorted(rows, reverse=True), key=lambda row: row[0]):
        outcomes = [actual for _, actual in group]
        added_tp = sum(outcomes)
        added_fp = len(outcomes) - added_tp
        if positives and negatives:
            auroc += added_fp * (tp + added_tp * 0.5) / (positives * negatives)
        tp += added_tp
        fp += added_fp
        if positives:
            average_precision += (added_tp / positives) * (tp / (tp + fp))
    bins: list[list[tuple[float, bool]]] = [[] for _ in range(10)]
    for score, actual in rows:
        bins[min(9, int(score * 10))].append((score, actual))
    return {
        "auroc": auroc if positives and negatives else None,
        "auprc_average_precision": average_precision if positives else None,
        "brier_score": sum((score - actual) ** 2 for score, actual in rows) / len(rows) if rows else None,
        "calibration": [
            {"lower_bound": index / 10, "count": len(items),
             "mean_score": sum(score for score, _ in items) / len(items),
             "positive_rate": sum(actual for _, actual in items) / len(items)}
            for index, items in enumerate(bins) if items
        ],
    }


def calibrate(rows: list[tuple[float, bool]]) -> dict[str, float] | None:
    # Search an explicit deterministic grid using validation samples only.
    if len({actual for _, actual in rows}) < 2:
        return None
    reviews = []
    blocks = []
    for step in range(101):
        threshold = step / 100
        stats = metrics(rows, threshold)
        recall = stats["recall"]
        precision = stats["precision"]
        if recall is not None and recall >= 0.95:
            reviews.append(threshold)
        if precision is not None and precision >= 0.95:
            blocks.append(threshold)
    if not blocks:
        return None
    review = max((value for value in reviews if value < blocks[-1]), default=None)
    if review is None:
        return None
    return {"review": review, "block": next(value for value in blocks if value > review)}


def evaluate_dataset(
    dataset: Dataset, dataset_hash: str, classifier: TextClassifier, model_revision: str,
    *, fairlearn: bool = False,
) -> dict[str, object]:
    splits: dict[str, list[tuple[Sample, dict[str, float]]]] = {"validation": [], "test": []}
    for sample in dataset.samples:
        splits[sample.split].append((sample, classifier.classify(sample.text)["scores"]))
    results = {}
    thresholds_by_label: dict[str, dict[str, float] | None] = {}
    for label in sorted(dataset.categories):
        validation, validation_missing = labeled_scores(splits["validation"], label)
        test, test_missing = labeled_scores(splits["test"], label)
        thresholds = None if validation_missing else calibrate(validation)
        thresholds_by_label[label] = thresholds
        results[label] = {
            "candidate_thresholds": thresholds,
            "validation_missing": validation_missing,
            "test_missing": test_missing,
            "validation_rows": len(validation),
            "test_rows": len(test),
            "held_out_ranking": ranking_metrics(test) if test and not test_missing else None,
            "held_out_metrics": {
                key: metrics(test, value) for key, value in thresholds.items()
            } if thresholds and test and not test_missing else None,
        }
    languages = sorted({sample.language for sample in dataset.samples if sample.language})
    language_groups = {}
    for language in languages:
        group = [item for item in splits["test"] if item[0].language == language]
        if not group:
            continue
        by_category = {}
        for label in sorted(dataset.categories):
            rows, missing = labeled_scores(group, label)
            thresholds = thresholds_by_label[label]
            by_category[label] = {
                "test_rows": len(rows), "test_missing": missing,
                "held_out_ranking": ranking_metrics(rows) if rows and not missing else None,
                "held_out_metrics": {key: metrics(rows, value) for key, value in thresholds.items()}
                if thresholds and rows and not missing else None,
            }
        language_groups[language] = by_category
    report: dict[str, object] = {
        "report_version": 2, "dataset_version": dataset.version,
        "dataset_sha256": dataset_hash, "dataset_kind": dataset.kind,
        "dataset_source": dataset.source, "dataset_license": dataset.license,
        "model_revision": model_revision, "calibration_grid_step": 0.01,
        "review_recall_target": 0.95, "block_precision_target": 0.95,
        "production_approved": False, "categories": results,
        "language_groups": language_groups,
        "language_annotation": "dataset_supplied",
        "unannotated_test_rows": sum(sample.language is None for sample, _ in splits["test"]),
    }
    if fairlearn:
        from fairness_audit import language_group_metrics

        audits: dict[str, object] = {}
        for label in sorted(dataset.categories):
            thresholds = thresholds_by_label[label]
            observations = [
                (sample.language, sample.labels[label], scores[label])
                for sample, scores in splits["test"]
                if sample.language is not None and label in scores and probability(scores[label])
            ]
            if not thresholds or len(observations) != len(splits["test"]):
                audits[label] = {"status": "inconclusive", "reason": "missing threshold, language or score"}
            else:
                audits[label] = {
                    key: language_group_metrics(observations, value)
                    for key, value in thresholds.items()
                }
        report["fairlearn_language_audit"] = audits
    return report


def labeled_scores(
    items: Iterable[tuple[Sample, dict[str, float]]], label: str,
) -> tuple[list[tuple[float, bool]], int]:
    rows = []
    missing = 0
    for sample, scores in items:
        if label in scores and probability(scores[label]):
            rows.append((scores[label], sample.labels[label]))
        else:
            missing += 1
    return rows, missing


def main() -> None:
    from advanced import load_local_classifier

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("model_path")
    parser.add_argument("model_revision", help="Immutable upstream revision or local artifact ID")
    parser.add_argument("--fairlearn", action="store_true", help="Optional offline language-group diagnostics")
    parser.add_argument("--fairlearn-html", type=Path, help="Create a new language-group HTML report")
    args = parser.parse_args()
    if args.fairlearn_html and not args.fairlearn:
        parser.error("--fairlearn-html requires --fairlearn")
    try:
        dataset, digest = load_dataset(args.dataset)
        classifier = TextClassifier(load_local_classifier(args.model_path))
    except (ValueError, OSError, RuntimeError, ImportError):
        parser.exit(2, "Dataset or local CPU model could not be loaded.\n")
    try:
        report = evaluate_dataset(dataset, digest, classifier, args.model_revision, fairlearn=args.fairlearn)
    except (ValueError, ImportError):
        parser.exit(2, "Evaluation profile unavailable or invalid. Check optional dependencies and input.\n")
    if args.fairlearn_html:
        from fairness_audit import render_language_audit

        try:
            audit = report["fairlearn_language_audit"]
            if not isinstance(audit, dict):
                raise ValueError("Expected language audit metrics")
            output = render_language_audit(audit)
            with args.fairlearn_html.open("x", encoding="utf-8") as target:
                target.write(output)
        except (OSError, ValueError):
            parser.exit(2, "Could not create a new HTML report. Choose a new destination.\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
