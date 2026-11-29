"""Compare held-out reports without treating synthetic evidence as release approval."""
import math

RANKING = {"auroc": 1, "auprc_average_precision": 1, "brier_score": -1}
CLASSIFICATION = {"precision": 1, "recall": 1, "f1": 1}


def valid_metric(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def compare_reports(baseline: dict, candidate: dict, tolerance: float = 0.02) -> dict:
    if not valid_metric(tolerance):
        raise ValueError("Invalid regression tolerance")
    comparable = ("report_version", "dataset_sha256", "dataset_kind",
                  "calibration_grid_step", "review_recall_target", "block_precision_target")
    if any(k not in baseline or k not in candidate or baseline[k] != candidate[k] for k in comparable):
        raise ValueError("Reports must use identical dataset and evaluation protocol")
    if not baseline.get("dataset_sha256") or not baseline.get("model_revision") or not candidate.get("model_revision"):
        raise ValueError("Missing evaluation identity")
    left = baseline.get("categories")
    right = candidate.get("categories")
    if not isinstance(left, dict) or not left or not isinstance(right, dict) or left.keys() != right.keys():
        raise ValueError("Reports must use the same categories")
    changes = []
    incomplete = []
    for label in sorted(left):
        first, second = left[label], right[label]
        if (first.get("test_missing") != 0 or second.get("test_missing") != 0
                or first.get("validation_missing") != 0 or second.get("validation_missing") != 0
                or first.get("test_rows") != second.get("test_rows")
                or first.get("validation_rows") != second.get("validation_rows")
                or not first.get("test_rows") or not first.get("validation_rows")):
            incomplete.append(label + ":coverage")
            continue

        def compare_group(name, a, b, measures):
            for metric, direction in measures.items():
                previous = (a or {}).get(metric)
                current = (b or {}).get(metric)
                if not valid_metric(previous) or not valid_metric(current):
                    incomplete.append(f"{label}:{name}:{metric}")
                    continue
                delta = current - previous
                changes.append({
                    "category": label, "group": name, "metric": metric,
                    "baseline": previous, "candidate": current, "delta": delta,
                    "regression": direction * delta < -tolerance,
                })

        compare_group("ranking", first.get("held_out_ranking"), second.get("held_out_ranking"), RANKING)
        for decision in ("review", "block"):
            compare_group(decision, (first.get("held_out_metrics") or {}).get(decision),
                          (second.get("held_out_metrics") or {}).get(decision), CLASSIFICATION)
    # Annotated language groups use the same global validation thresholds.
    left_groups = baseline.get("language_groups", {})
    right_groups = candidate.get("language_groups", {})
    if left_groups.keys() != right_groups.keys():
        raise ValueError("Reports must use the same language groups")
    for language in sorted(left_groups):
        if left_groups[language].keys() != right_groups[language].keys():
            raise ValueError("Reports must use the same language categories")
        for label in sorted(left_groups[language]):
            first, second = left_groups[language][label], right_groups[language][label]
            if (first.get("test_missing") != 0 or second.get("test_missing") != 0
                    or first.get("test_rows") != second.get("test_rows") or not first.get("test_rows")):
                incomplete.append(f"{language}:{label}:coverage")
                continue
            compare_group(f"{language}:ranking", first.get("held_out_ranking"), second.get("held_out_ranking"), RANKING)
            for decision in ("review", "block"):
                compare_group(f"{language}:{decision}", (first.get("held_out_metrics") or {}).get(decision),
                              (second.get("held_out_metrics") or {}).get(decision), CLASSIFICATION)
    regressions = sum(change["regression"] for change in changes)
    return {
        "dataset_sha256": baseline["dataset_sha256"],
        "dataset_kind": baseline["dataset_kind"],
        "baseline_model": baseline["model_revision"], "candidate_model": candidate["model_revision"],
        "absolute_tolerance": tolerance, "changes": changes, "incomplete": incomplete,
        "regressions": regressions,
        "status": "regression" if regressions else "inconclusive" if incomplete or not changes else "no_detected_regression",
        "production_approved": False,
    }
