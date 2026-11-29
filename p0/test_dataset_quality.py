import pytest

from dataset_quality import AnnotationReview, QualityInput, build_proposal, inspect_quality


def observations():
    rows = [{
        "id": f"sample-{index}", "split": "review", "fold": index % 3, "label": index >= 60,
        "positive_probability": 0.97 if index >= 60 else 0.03,
        "features": [float(index % 5)],
    } for index in range(120)]
    rows[4].update(positive_probability=0.99, features=[150.0], content_digest="c" * 64)
    rows[5]["content_digest"] = "c" * 64
    rows.append({
        "id": "excluded", "split": "held_out", "fold": 0, "label": False, "positive_probability": 0.99,
        "content_digest": "c" * 64,
    })
    return QualityInput.model_validate({
        "schema_version": 1, "prediction_method": "out_of_fold", "dataset_sha256": "a" * 64,
        "model_revision": "fixture-v1", "prediction_manifest_sha256": "b" * 64, "rows": rows,
    })


def test_cleanlab_review_is_offline_non_mutating_and_excludes_holdout():
    pytest.importorskip("cleanlab")
    data = observations()
    original = data.model_dump_json()
    report = inspect_quality(data)
    assert report["held_out_rows_excluded"] == 1
    assert report["duplicate_groups"] == [["sample-4", "sample-5"]]
    assert report["outliers"] == [{"id": "sample-4", "feature_index": 0}]
    assert all(candidate["id"] != "excluded" for candidate in report["candidates"])
    assert {"id": "sample-4", "observed_label": False, "proposed_label": True} in report["candidates"]
    review = AnnotationReview.model_validate({
        "schema_version": 1, "audit_sha256": report["audit_sha256"], "reviewer": "reviewer-fixture",
        "decisions": [{"id": "sample-4", "action": "accept"}],
    })
    result = build_proposal(report, review)
    assert result["proposed_corrections"] == [{"id": "sample-4", "observed_label": False, "proposed_label": True}]
    assert result["parent_audit_sha256"] == report["audit_sha256"]
    assert data.model_dump_json() == original
    with pytest.raises(ValueError, match="different audit"):
        build_proposal(report, review.model_copy(update={"audit_sha256": "0" * 64}))


def test_reject_unusable_cross_validation_before_optional_import():
    data = observations()
    for row in data.rows:
        row.fold = 0
    with pytest.raises(ValueError, match="two folds"):
        inspect_quality(data)
