"""Optional numeric prediction drift report; no labels, texts or live decisions."""
import argparse
import json
import math
import os
from importlib.metadata import version
from numbers import Real
from pathlib import Path

from mlflow_export import read_json

MAX_ROWS = 20_000
MIN_ROWS = 100
THRESHOLD = 0.05


def validate_window(values):
    if not isinstance(values, list) or not MIN_ROWS <= len(values) <= MAX_ROWS:
        raise ValueError("Invalid window size")
    if any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in values):
        raise ValueError("Expected finite probability observations")
    return [float(v) for v in values]


def prediction_drift(reference, current, *, threshold=THRESHOLD):
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 < threshold <= 10:
        raise ValueError("Invalid drift threshold")
    reference = validate_window(reference)
    current = validate_window(current)
    os.environ["DO_NOT_TRACK"] = "1"
    from evidently import Report
    from evidently.metrics import ValueDrift
    from evidently import Dataset, DataDefinition
    import pandas as pd

    def dataset(values):
        return Dataset.from_pandas(pd.DataFrame({"score": values}),
                                   data_definition=DataDefinition(numerical_columns=["score"]))

    snapshot = Report([ValueDrift(column="score", method="wasserstein", threshold=threshold)],
                      include_tests=False).run(dataset(current), dataset(reference))
    entries = snapshot.dict()["metrics"]
    if len(entries) != 1:
        raise ValueError("Unexpected drift report contract")
    value = entries[0].get("value")
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid drift metric")
    return {"backend": "evidently", "backend_version": version("evidently"),
            "method": "wasserstein", "threshold": threshold,
            "score": float(value), "status": "drift_detected" if value >= threshold else "no_detected_drift",
            "reference_rows": len(reference), "current_rows": len(current),
            "production_approved": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args()
    try:
        result = prediction_drift(read_json(args.reference), read_json(args.current))
    except Exception:
        parser.exit(2, "Drift evaluation unavailable or invalid; no decision made.\n")
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
