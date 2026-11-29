"""Measure synthetic local tracking or drift work, not inference."""
import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from drift_audit import prediction_drift
from mlflow_export import export_run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["mlflow", "drift"])
    parser.add_argument("--workspace", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.workspace is None:
        with TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), args.profile,
                            "--workspace", tmp], check=True)
        return
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    report = {"report_version": 2, "dataset_sha256": "a" * 64, "dataset_kind": "synthetic",
              "model_revision": "fixture", "categories": {"example": {
                  "test_rows": 1000, "validation_rows": 1000, "test_missing": 0,
                  "validation_missing": 0, "held_out_ranking": {"auroc": 0.8}}}}
    values = [i / 5000 for i in range(5000)]
    def run():
        if args.profile == "mlflow":
            export_run(report, args.workspace)
        else:
            prediction_drift(values, values)
    run()
    timings = []
    for _ in range(5):
        start = perf_counter()
        run()
        timings.append(perf_counter() - start)
    packages = ("mlflow", "sqlalchemy") if args.profile == "mlflow" else ("evidently", "pandas", "numpy")
    print(json.dumps({"profile": args.profile, "versions": {name: version(name) for name in packages}, "workload": "synthetic_aggregate",
                      "observations": 5000 if args.profile == "drift" else None,
                      "seconds": timings, "median_seconds": statistics.median(timings),
                      "python": platform.python_version(), "platform": platform.platform(),
                      "production_approved": False}, indent=2))


if __name__ == "__main__":
    main()
