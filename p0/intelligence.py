"""Conservative policy evaluation for model-specific risk labels."""
import math


def probability(value):
    return type(value) in (float, int) and math.isfinite(value) and 0 <= value <= 1


def validate_policy(policy):
    if not isinstance(policy, dict) or policy.get("calibrated") is not True:
        raise ValueError("Explicit calibrated policy required")
    labels = policy.get("labels")
    if not isinstance(labels, dict) or not labels:
        raise ValueError("At least one risk label is required")
    for label, limits in labels.items():
        if not isinstance(label, str) or not label or not isinstance(limits, dict):
            raise ValueError("Invalid label configuration")
        if set(limits) != {"review", "block"}:
            raise ValueError("Expected review and block thresholds")
        r, b = limits["review"], limits["block"]
        if not probability(r) or not probability(b) or r >= b:
            raise ValueError("Expected 0 <= review < block <= 1")
    mapping = policy.get("label_map", {})
    if not isinstance(mapping, dict) or any(
        not isinstance(source, str) or not source or not isinstance(target, str) or not target
        for source, target in mapping.items()
    ):
        raise ValueError("Expected a mapping of model labels to risk categories")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Risk category mappings must be unique")
    return labels


def evaluate(scores, policy):
    labels = validate_policy(policy)
    if not isinstance(scores, dict) or not scores or not all(probability(v) for v in scores.values()):
        return "REVIEW", []
    if not set(labels).issubset(scores):
        return "REVIEW", []
    blocked = sorted(k for k, v in labels.items() if scores[k] >= v["block"])
    if blocked:
        return "BLOCK", blocked
    review = sorted(k for k, v in labels.items() if scores[k] >= v["review"])
    return ("REVIEW", review) if review else ("ALLOW", [])


def policy_decision(scores, thresholds, calibrated=False):
    """Legacy threshold API: retain its review-only risk routing."""
    if not calibrated or not scores or set(scores) != set(thresholds):
        return "REVIEW"
    if not all(probability(x) for x in [*scores.values(), *thresholds.values()]):
        return "REVIEW"
    return "REVIEW" if any(scores[k] >= thresholds[k] for k in scores) else "ALLOW"
