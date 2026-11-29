import pytest
from pydantic import ValidationError

from deployment_guardian import Config, Metrics, assess


def config(**changes):
    return Config.model_validate({
        "champion": "a" * 64, "candidate": "b" * 64, "environment": "local",
        "stages": [10, 40, 100], "min_samples": 2, **changes,
    })


@pytest.mark.parametrize("stages", [[5, 5], [40, 10], [0], [101], [True], []])
def test_rejects_invalid_canary_stages(stages):
    with pytest.raises(ValidationError):
        config(stages=stages)


@pytest.mark.parametrize(("metrics", "status"), [
    (Metrics(), "missing"),
    (Metrics(scored=1), "insufficient"),
    (Metrics(inconclusive=2), "insufficient"),
    (Metrics(scored=1, failed=1), "degraded"),
    (Metrics(scored=2, disagreed=1), "degraded"),
    (Metrics(scored=2, elapsed_seconds=6), "degraded"),
    (Metrics(scored=2, elapsed_seconds=2), "healthy"),
])
def test_health_needs_comparable_observations_within_budget(metrics, status):
    assert assess(config(), metrics).status == status
