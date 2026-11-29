import json

import pytest

from fairness_audit import language_group_metrics


def fixture_rows():
    return [
        ("en", True, 0.9), ("en", False, 0.1),
        ("hi", True, 0.1), ("hi", False, 0.9),
    ]


def test_reject_invalid_input_before_optional_import():
    with pytest.raises(ValueError, match="threshold"):
        language_group_metrics([], float("nan"))
    with pytest.raises(ValueError, match="observation"):
        language_group_metrics([("en", True, float("inf"))], 0.5)
    with pytest.raises(ValueError, match="observation"):
        language_group_metrics([("private identifier", True, 0.5)], 0.5)
    with pytest.raises(ValueError, match="support"):
        language_group_metrics([], 0.5, min_group_size=1)


def test_real_fairlearn_group_metrics():
    pytest.importorskip("fairlearn")
    result = language_group_metrics(fixture_rows(), 0.5, min_group_size=2)
    assert result["status"] == "measured"
    assert result["groups"]["en"]["false_positive_rate"] == 0
    assert result["groups"]["hi"]["false_negative_rate"] == 1
    assert result["max_minus_min"]["false_positive_rate"] == 1
    assert result["max_minus_min"]["selection_rate"] == 0
    assert result["production_approved"] is False
    json.dumps(result, allow_nan=False)


def test_real_fairlearn_suppresses_small_groups_and_undefined_rates():
    pytest.importorskip("fairlearn")
    rows = fixture_rows() + [("bn", False, 0.1)]
    result = language_group_metrics(rows, 0.5, min_group_size=2)
    assert result["suppressed_groups"] == 1
    assert "bn" not in result["groups"]
    assert result["status"] == "inconclusive"
    assert result["max_minus_min"]["false_positive_rate"] is None
    result = language_group_metrics([("en", True, 0.9)] * 2 + fixture_rows()[2:], 0.5, min_group_size=2)
    assert result["groups"]["en"]["false_positive_rate"] is None
    assert result["status"] == "inconclusive"
    json.dumps(result, allow_nan=False)


def test_offline_evaluator_uses_held_out_rows_only():
    pytest.importorskip("fairlearn")
    from core import TextClassifier
    from evaluation import Dataset, evaluate_dataset

    data = {
        "schema_version": 1, "version": "fixture", "source": "synthetic", "license": "CC0-1.0",
        "kind": "synthetic", "categories": ["risk"], "samples": [],
    }
    for split, n in (("validation", 4), ("test", 20)):
        for language in ("en", "hi"):
            for i in range(n):
                text = ("Red" if i % 2 == 0 else "Blue") + f" notebook {split} {language} {i}"
                data["samples"].append({
                    "text": text, "split": split, "language": language, "labels": {"risk": i % 2 == 0},
                })
    classifier = TextClassifier(lambda text: [{"label": "risk", "score": 0.9 if text.startswith("Red") else 0.1}])
    ds = Dataset.model_validate(data)
    default = evaluate_dataset(ds, "a" * 64, classifier, "fixture")
    assert "fairlearn_language_audit" not in default
    report = evaluate_dataset(ds, "a" * 64, classifier, "fixture", fairlearn=True)
    audit = report["fairlearn_language_audit"]["risk"]["review"]
    assert audit["groups"]["en"]["rows"] == 20
    assert audit["groups"]["hi"]["rows"] == 20
    assert audit["production_approved"] is False
    assert "notebook" not in json.dumps(report)
    data["samples"][-1].pop("language")
    report = evaluate_dataset(Dataset.model_validate(data), "b" * 64, classifier, "fixture", fairlearn=True)
    assert report["fairlearn_language_audit"]["risk"]["status"] == "inconclusive"


def test_group_confusion_counts_and_denominator_specific_intervals():
    pytest.importorskip("fairlearn")
    rows = [("en", True, 0.9)] * 10 + [("en", False, 0.8)] * 5 + [("en", False, 0.1)] * 15
    result = language_group_metrics(rows, 0.5)
    group = result["groups"]["en"]
    assert group["confusion"] == {"tp": 10, "tn": 15, "fp": 5, "fn": 0}
    assert group["intervals"]["false_negative_rate"] is None
    assert group["intervals"]["false_positive_rate"] == pytest.approx([0.11186, 0.46870], abs=1e-5)
    assert result["interval_method"] == "wilson_95_descriptive"



def test_html_language_report_only_renders_aggregate_metrics():
    pytest.importorskip("fairlearn")
    from fairness_audit import render_language_audit

    audit = language_group_metrics(fixture_rows() * 15, 0.5)
    report = render_language_audit({"<check>": {"review": audit}})
    assert "<h2>&lt;check&gt;</h2>" in report
    assert "<meter" in report
    assert '<th scope="row">hi</th>' in report
    assert "False-positive rate" in report
