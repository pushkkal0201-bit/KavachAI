"""Optional offline Fairlearn adapter for supplied language groups.

Uses only numeric held-out observations; does not infer sensitive traits,
make enforcement decisions, or claim demographic fairness.
"""
import html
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


def wilson_interval(successes: int, trials: int, minimum: int) -> list[float] | None:
    if trials < minimum:
        return None
    z = 1.959963984540054
    rate = successes / trials
    normalizer = 1 + z * z / trials
    center = (rate + z * z / (2 * trials)) / normalizer
    margin = z * math.sqrt(rate * (1 - rate) / trials + z * z / (4 * trials * trials)) / normalizer
    return [max(0.0, center - margin), min(1.0, center + margin)]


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
    outcomes: dict[str, Counter[str]] = {}
    for group, actual, score in filtered:
        predicted = score >= threshold
        outcome = "tp" if actual and predicted else "fn" if actual else "fp" if predicted else "tn"
        outcomes.setdefault(group, Counter())[outcome] += 1
    metrics: dict[str, dict] = {}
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
            counts_by_outcome = {name: outcomes[group][name] for name in ("tp", "tn", "fp", "fn")}
            tp, tn, fp, fn = counts_by_outcome.values()
            intervals = {
                "selection_rate": wilson_interval(tp + fp, counts[group], min_group_size),
                "false_positive_rate": wilson_interval(fp, fp + tn, min_group_size),
                "false_negative_rate": wilson_interval(fn, fn + tp, min_group_size),
            }
            metrics[group] = {
                "rows": counts[group], "confusion": counts_by_outcome, "intervals": intervals,
                **{metric: _finite(value) for metric, value in frame.by_group.loc[group].items()},
            }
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
        "interval_method": "wilson_95_descriptive",
        "suppressed_groups": len(counts) - len(eligible),
        "max_minus_min": differences, "status": status,
        "production_approved": False,
    }


def render_language_audit(audits: dict) -> str:
    """Render the existing aggregate report without source text or external assets."""
    def rate_cell(value: float | None, interval: list[float] | None, name: str) -> str:
        if value is None:
            return "<td>Unavailable</td>"
        bounds = f" ({interval[0]:.1%}–{interval[1]:.1%})" if interval else ""
        return f'<td><meter min="0" max="1" value="{value:.6f}" aria-label="{name}"></meter> {value:.1%}{bounds}</td>'

    sections = []
    for category, thresholds in sorted(audits.items()):
        sections.append(f"<h2>{html.escape(category)}</h2>")
        for stage in ("review", "block"):
            audit = thresholds.get(stage)
            if not audit or not audit["groups"]:
                sections.append(f"<p>{stage.capitalize()} metrics unavailable.</p>")
                continue
            sections.append(
                f'<table><caption>{stage.capitalize()} threshold {audit["threshold"]:.2f}</caption>'
                '<thead><tr><th scope="col">Language</th><th scope="col">Rows</th>'
                '<th scope="col">Selection rate</th><th scope="col">False-positive rate</th>'
                '<th scope="col">False-negative rate</th></tr></thead><tbody>'
            )
            for language, group in sorted(audit["groups"].items()):
                cells = "".join(
                    rate_cell(group[metric], group["intervals"][metric], label)
                    for metric, label in (
                        ("selection_rate", "Selection rate"), ("false_positive_rate", "False-positive rate"),
                        ("false_negative_rate", "False-negative rate"),
                    )
                )
                sections.append(
                    f'<tr><th scope="row">{html.escape(language)}</th><td>{group["rows"]}</td>{cells}</tr>'
                )
            sections.append("</tbody></table>")
            if audit["suppressed_groups"]:
                sections.append(f'<p>Groups below the support floor: {audit["suppressed_groups"]}</p>')
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Language-group evaluation</title>'
        '<style>body{font-family:system-ui;margin:2rem;color:#102034}table{border-collapse:collapse}'
        'th,td{padding:.6rem;text-align:left;border-bottom:1px solid #d2dce7}'
        'meter{width:6rem;accent-color:#0b6b58}</style>'
        '<h1>Language-group evaluation</h1><p>Held-out rates with descriptive 95% Wilson intervals where supported.</p>'
        + "".join(sections) + "</html>"
    )
