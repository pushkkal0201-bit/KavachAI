import hashlib
import json

import pytest

from drift_audit import prediction_drift
from mlflow_export import aggregate_report, export_run


def fixture():
    return {"report_version": 2, "dataset_sha256": "a" * 64, "dataset_kind": "synthetic",
            "model_revision": "private synthetic revision", "dataset_source": "private source",
            "production_approved": True, "categories": {"example": {
                "validation_rows": 20, "test_rows": 20, "validation_missing": 0, "test_missing": 0,
                "held_out_ranking": {"auroc": 0.8, "brier_score": 0.1, "other": "private text"},
                "held_out_metrics": {"review": {"precision": 0.7, "recall": None}}
            }}}


def test_aggregate_allowlist_and_missing():
    params, metrics = aggregate_report(fixture())
    prefix = "category." + hashlib.sha256(b"example").hexdigest()
    assert metrics[prefix + ".ranking.auroc"] == 0.8
    assert params["production_approved"] == "false"
    assert "private" not in json.dumps([params, metrics])
    data = fixture()
    data["categories"]["example"]["test_missing"] = 1
    assert prefix + ".ranking.auroc" not in aggregate_report(data)[1]
    data = fixture()
    data["categories"]["example"]["held_out_ranking"]["auroc"] = float("nan")
    with pytest.raises(ValueError):
        aggregate_report(data)


def test_invalid_drift_input():
    with pytest.raises(ValueError):
        prediction_drift([0.1], [0.1])
    with pytest.raises(ValueError):
        prediction_drift([0.1] * 100, [float("inf")] * 100)


def test_real_mlflow_local_roundtrip(tmp_path):
    pytest.importorskip("mlflow")
    import os
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    os.environ["DO_NOT_TRACK"] = "1"
    from mlflow.tracking import MlflowClient
    result = export_run(fixture(), tmp_path)
    uri = "sqlite:///" + (tmp_path / "tracking.db").as_posix()
    run = MlflowClient(tracking_uri=uri, registry_uri=uri).get_run(result["run_id"])
    params, metrics = aggregate_report(fixture())
    assert run.info.status == "FINISHED"
    assert run.data.params == params
    assert run.data.metrics == metrics
    assert result["production_approved"] is False
    assert not list((tmp_path / "artifacts").rglob("*.pkl"))


def test_real_evidently_shift():
    pytest.importorskip("evidently")
    baseline = [i / 1000 for i in range(100, 300)]
    same = prediction_drift(baseline, baseline)
    shifted = prediction_drift(baseline, [v + 0.5 for v in baseline])
    assert same["status"] == "no_detected_drift"
    assert same["score"] == pytest.approx(0)
    assert shifted["status"] == "drift_detected"
    assert shifted["score"] > 0
    assert shifted["production_approved"] is False
