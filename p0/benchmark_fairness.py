"""Reproducible synthetic numeric CPU benchmark; not model accuracy evidence."""
import json
import platform
import statistics
from importlib.metadata import version
from time import perf_counter

from fairness_audit import language_group_metrics


def main():
    rows = [("en" if i % 4 < 2 else "hi", i % 2 == 0, ((i * 37) % 101) / 100)
            for i in range(5000)]
    language_group_metrics(rows, 0.5)
    timings = []
    for _ in range(5):
        start = perf_counter()
        result = language_group_metrics(rows, 0.5)
        timings.append(perf_counter() - start)
        assert result["status"] == "measured"
    print(json.dumps({
        "workload": "synthetic_numeric_only", "rows": len(rows), "repetitions": len(timings),
        "seconds": timings, "median_seconds": statistics.median(timings),
        "python": platform.python_version(), "platform": platform.platform(),
        "processor": platform.processor(), "fairlearn": version("fairlearn"),
        "production_approved": False,
    }, indent=2))


if __name__ == "__main__":
    main()
