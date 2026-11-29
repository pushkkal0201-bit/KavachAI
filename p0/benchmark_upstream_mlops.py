"""Measure synthetic local tracking or drift work, not inference."""
import argparse
import json
import os
import platform
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from drift_audit import prediction_drift
from mlflow_export import export_run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["mlflow", "drift"])
    args = parser.parse_args()
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    report = {"report_version": 2, "dataset_sha256": "a" * 64, "dataset_kind": "synthetic",
              "model_revision": "fixture", "categories": {"example": {
                  "test_rows": 1000, "validation_rows": 1000, "test_missing": 0,
                  "validation_missing": 0, "held_out_ranking": {"auroc": 0.8}}}}
    values = [i / 5000 for i in range(5000)]
    with TemporaryDirectory() as tmp:
        def run():
            if args.profile == "mlflow":
                export_run(report, Path(tmp))
            else:
                prediction_drift(values, values)
        run()
        timings = []
        for _ in range(5):
            start = perf_counter()
            run()
            timings.append(perf_counter() - start)
        print(json.dumps({"profile": args.profile, "workload": "synthetic_aggregate",
                          "observations": 5000 if args.profile == "drift" else None,
                          "seconds": timings, "median_seconds": statistics.median(timings),
                          "python": platform.python_version(), "platform": platform.platform(),
                          "production_approved": False}, indent=2))


if __name__ == "__main__":
    main()
