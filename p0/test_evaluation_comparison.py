import copy
import hashlib
import json

import pytest

from core import TextClassifier
from dataset_registry import Provenance, register_dataset
from evaluation import Dataset, evaluate_dataset
from evaluation_comparison import compare_reports


def dataset():
    return {
        "schema_version": 1, "version": "synthetic-1", "source": "https://example.invalid/data",
        "license": "CC0-1.0", "kind": "synthetic", "categories": ["risk"],
        "samples": [
            {"text": "Red notebook", "language": "en", "split": "validation", "labels": {"risk": True}},
            {"text": "Blue notebook", "language": "en", "split": "validation", "labels": {"risk": False}},
            {"text": "Red pencil", "language": "en", "split": "test", "labels": {"risk": True}},
            {"text": "Blue pencil", "language": "en", "split": "test", "labels": {"risk": False}},
            {"text": "लाल फूल", "language": "hi", "split": "test", "labels": {"risk": True}},
            {"text": "नीला फूल", "language": "hi", "split": "test", "labels": {"risk": False}},
        ],
    }


def run_report(model="one", reverse=False):
    def adapter(text):
        high = text.startswith(("Red", "लाल"))
        if reverse and "notebook" not in text:
            high = not high
        return [{"label": "risk", "score": 0.9 if high else 0.1}]
    return evaluate_dataset(Dataset.model_validate(dataset()), "a" * 64, TextClassifier(adapter), model)


def test_language_reporting_and_comparison():
    baseline = run_report()
    candidate = run_report("two", True)
    assert baseline["language_groups"]["hi"]["risk"]["test_rows"] == 2
    assert baseline["language_groups"]["hi"]["risk"]["held_out_ranking"]["auroc"] == 1
    assert candidate["language_groups"]["hi"]["risk"]["held_out_ranking"]["auroc"] == 0
    result = compare_reports(baseline, candidate)
    assert result["status"] == "regression"
    assert result["regressions"] > 0
    assert any(item["group"] == "hi:ranking" and item["regression"] for item in result["changes"])
    assert result["production_approved"] is False
    assert compare_reports(baseline, baseline)["status"] == "no_detected_regression"


def test_incomparable_and_missing_reports():
    baseline = run_report()
    other = copy.deepcopy(baseline)
    other["dataset_sha256"] = "b" * 64
    with pytest.raises(ValueError):
        compare_reports(baseline, other)
    other = copy.deepcopy(baseline)
    other["categories"]["risk"]["test_missing"] = 1
    assert compare_reports(baseline, other)["status"] == "inconclusive"


def test_registry_provenance_and_immutability(tmp_path):
    source = tmp_path / "dataset.json"
    source.write_text(json.dumps(dataset()), encoding="utf-8")
    manifest = Provenance(
        source="https://example.invalid/data", revision="fixture-1", license="CC0-1.0",
        license_url="https://example.invalid/license",
        dataset_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        review_reference="synthetic-fixture", intended_use="moderation_evaluation",
    )
    database = tmp_path / "registry.db"
    record = register_dataset(database, source, manifest)
    assert record["split_counts"] == {"validation": 2, "test": 4}
    assert record["languages"] == ["en", "hi"]
    assert register_dataset(database, source, manifest) == record
    with pytest.raises(ValueError, match="immutable"):
        register_dataset(database, source, manifest.model_copy(update={"revision": "different"}))
    assert b"Red notebook" not in database.read_bytes()
    source.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="digest"):
        register_dataset(database, source, manifest)

def test_missing_global_coverage_does_not_break_language_comparison():
    baseline = run_report()
    candidate = copy.deepcopy(baseline)
    candidate["categories"]["risk"]["test_missing"] = 1
    result = compare_reports(baseline, candidate)
    assert result["status"] == "inconclusive"
    assert "risk:coverage" in result["incomplete"]
    assert any(row["group"] == "hi:ranking" for row in result["changes"])
    assert result["production_approved"] is False
