"""Optional offline, aggregate-only export of native evaluation reports."""
import argparse
import hashlib
import json
import math
import os
import re
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
RANKING = ("auroc", "auprc_average_precision", "brier_score")
METRICS = ("precision", "recall", "f1")


def read_json(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Input exceeds size limit")
    return json.loads(raw)


def aggregate_report(report: dict) -> tuple[dict, dict]:
    if not isinstance(report, dict) or report.get("report_version") not in (1, 2):
        raise ValueError("Unsupported report format")
    digest = report.get("dataset_sha256")
    revision = report.get("model_revision")
    kind = report.get("dataset_kind")
    categories = report.get("categories")
    if (not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or not isinstance(revision, str) or not 1 <= len(revision) <= 256
            or kind not in ("synthetic", "representative")
            or not isinstance(categories, dict) or not 1 <= len(categories) <= 100):
        raise ValueError("Invalid evaluation identity")
    params = {
        "dataset_sha256": digest,
        "model_revision_sha256": hashlib.sha256(revision.encode()).hexdigest(),
        "dataset_kind": kind, "report_version": str(report["report_version"]),
        "production_approved": "false",
    }
    output = {}

    def collect(prefix, values, keys):
        if values is None:
            return
        if not isinstance(values, dict):
            raise ValueError("Invalid metrics")
        for key in keys:
            value = values.get(key)
            if value is None:
                continue
            if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError("Invalid metric value")
            output[f"{prefix}.{key}"] = float(value)

    for label, summary in sorted(categories.items()):
        if not isinstance(label, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", label) or not isinstance(summary, dict):
            raise ValueError("Invalid category")
        # Category keys may be operator-defined; hash them rather than export free text.
        prefix = "category." + hashlib.sha256(label.encode()).hexdigest()
        for key in ("validation_rows", "test_rows", "validation_missing", "test_missing"):
            value = summary.get(key)
            if type(value) is not int or not 0 <= value <= 100_000_000:
                raise ValueError("Invalid coverage counts")
            output[f"{prefix}.{key}"] = float(value)
        if summary["test_missing"] != 0 or summary["validation_missing"] != 0:
            continue
        collect(prefix + ".ranking", summary.get("held_out_ranking"), RANKING)
        held = summary.get("held_out_metrics") or {}
        if not isinstance(held, dict):
            raise ValueError("Invalid held-out metrics")
        for stage in ("review", "block"):
            collect(prefix + "." + stage, held.get(stage), METRICS)
    return params, output


def export_run(report: dict, directory: Path) -> dict:
    params, metrics = aggregate_report(report)
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).is_symlink() for name in ("tracking.db", "artifacts")):
        raise ValueError("Use a trusted local tracking directory")
    # Set before importing the optional package. No autologging, model loading,
    # raw artifacts, arbitrary tracking URIs, remote server or cloud credentials.
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    os.environ["DO_NOT_TRACK"] = "1"
    from mlflow.tracking import MlflowClient

    uri = "sqlite:///" + (directory / "tracking.db").as_posix()
    client = MlflowClient(tracking_uri=uri, registry_uri=uri)
    name = "kavachai-offline-evaluation"
    experiment = client.get_experiment_by_name(name)
    ident = experiment.experiment_id if experiment else client.create_experiment(
        name, artifact_location=(directory / "artifacts").as_uri()
    )
    run_id = client.create_run(ident, tags={"kavachai.advisory": "true"}).info.run_id
    try:
        for key, value in params.items():
            client.log_param(run_id, key, value)
        from mlflow.entities import Metric
        from time import time
        now = int(time() * 1000)
        entries = [Metric(key, value, now, 0) for key, value in metrics.items()]
        for start in range(0, len(entries), 500):
            client.log_batch(run_id, metrics=entries[start:start + 500])
        client.set_terminated(run_id, "FINISHED")
    except Exception:
        client.set_terminated(run_id, "FAILED")
        raise
    return {"run_id": run_id, "metric_count": len(metrics), "production_approved": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        data = read_json(args.report)
        if isinstance(data, dict) and "report" in data:
            data = data["report"]
        result = export_run(data, args.directory)
    except Exception:
        parser.exit(2, "Local tracking export failed; verify the report, dependencies and trusted directory.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
