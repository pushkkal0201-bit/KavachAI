"""Optional offline Fairlearn adapter for supplied language groups.

Uses only numeric held-out observations; does not infer sensitive traits,
make enforcement decisions, or claim demographic fairness.
"""
import math
import re
from collections import Counter
from importlib.metadata import version

MAX_ROWS = 100_000


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else float("nan")


def _selection(y_true, y_pred):
    return _ratio(sum(int(p) for p in y_pred), len(y_true))


def _false_positive(y_true, y_pred):
    return _ratio(sum(not t and p for t, p in zip(y_true, y_pred)), sum(not t for t in y_true))


def _false_negative(y_true, y_pred):
    return _ratio(sum(t and not p for t, p in zip(y_true, y_pred)), sum(bool(t) for t in y_true))


def _finite(value):
    result = float(value)
    return result if math.isfinite(result) else None


def language_group_metrics(
    rows: list[tuple[str, bool, float]], threshold: float, *, min_group_size: int = 20,
) -> dict:
    """Compare candidate positive predictions at a fixed validation threshold."""
    if (type(threshold) not in (int, float) or not math.isfinite(threshold)
            or not 0 <= threshold <= 1):
        raise ValueError("Invalid threshold")
    if type(min_group_size) is not int or not 2 <= min_group_size <= MAX_ROWS:
        raise ValueError("Invalid group support")
    if len(rows) > MAX_ROWS:
        raise ValueError("Group evaluation exceeds row budget")
    for group, actual, score in rows:
        if (not isinstance(group, str) or not re.fullmatch(r"[a-z]{2,3}", group)
                or type(actual) is not bool or type(score) not in (int, float)
                or not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError("Invalid numeric language observation")
    from fairlearn.metrics import MetricFrame

    counts = Counter(group for group, _, _ in rows)
    eligible = {group for group, count in counts.items() if count >= min_group_size}
    filtered = [(group, actual, score) for group, actual, score in rows if group in eligible]
    metrics = {}
    differences = {}
    if filtered:
        frame = MetricFrame(
            metrics={"selection_rate": _selection, "false_positive_rate": _false_positive,
                     "false_negative_rate": _false_negative},
            y_true=[actual for _, actual, _ in filtered],
            y_pred=[score >= threshold for _, _, score in filtered],
            sensitive_features=[group for group, _, _ in filtered],
        )
        for group in sorted(eligible):
            metrics[group] = {"rows": counts[group], **{
                metric: _finite(value) for metric, value in frame.by_group.loc[group].items()
            }}
        # Never hide an undefined group by comparing only groups with defined values.
        for name in ("selection_rate", "false_positive_rate", "false_negative_rate"):
            values = [item[name] for item in metrics.values()]
            differences[name] = (
                max(values) - min(values)
                if len(values) >= 2 and len(eligible) == len(counts) and all(v is not None for v in values)
                else None
            )
    status = ("measured" if len(eligible) >= 2 and len(eligible) == len(counts)
              and differences and all(v is not None for v in differences.values()) else "inconclusive")
    return {
        "backend": "fairlearn", "backend_version": version("fairlearn"),
        "group_attribute": "dataset_supplied_language", "threshold": threshold,
        "min_group_size": min_group_size, "groups": metrics,
        "suppressed_groups": len(counts) - len(eligible),
        "max_minus_min": differences, "status": status,
        "production_approved": False,
    }
