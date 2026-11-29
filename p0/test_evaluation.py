import json

import pytest

from core import TextClassifier
from evaluation import evaluate_dataset, load_dataset


def fixture():
    return {
        "schema_version": 1, "version": "fixture-1", "source": "Synthetic test examples",
        "license": "CC0-1.0", "kind": "synthetic", "categories": ["risk"],
        "samples": [
            {"text": "Purple notebook", "split": "validation", "labels": {"risk": True}},
            {"text": "Green notebook", "split": "validation", "labels": {"risk": False}},
            {"text": "Purple pencil", "split": "test", "labels": {"risk": False}},
            {"text": "Green pencil", "split": "test", "labels": {"risk": True}},
        ],
    }


def test_report_uses_held_out_split_for_metrics_only(tmp_path):
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(fixture()), encoding="utf-8")
    dataset, digest = load_dataset(path)
    classifier = TextClassifier(
        lambda text: [{"label": "risk", "score": 0.9 if text.startswith("Purple") else 0.1}]
    )
    report = evaluate_dataset(dataset, digest, classifier, "deterministic-fixture")
    assert report == evaluate_dataset(dataset, digest, classifier, "deterministic-fixture")
    risk = report["categories"]["risk"]
    assert risk["candidate_thresholds"] == {"review": 0.89, "block": 0.9}
    assert risk["held_out_metrics"]["block"]["fp"] == 1
    assert risk["held_out_metrics"]["block"]["fn"] == 1
    assert report["production_approved"] is False
    assert "Purple pencil" not in json.dumps(report)
    empty = evaluate_dataset(dataset, digest, TextClassifier(), "missing-model")
    assert empty["categories"]["risk"]["candidate_thresholds"] is None


def test_rejects_validation_test_overlap_without_echo(tmp_path):
    path = tmp_path / "fixture.json"
    data = fixture()
    data["samples"][2]["text"] = "  PURPLE  notebook  "
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Dataset schema or split validation failed") as error:
        load_dataset(path)
    assert "notebook" not in str(error.value)
