def policy_decision(scores, thresholds, calibrated=False):
    """Only apply thresholds to explicitly calibrated model outputs."""
    if not calibrated or not scores or set(scores)!=set(thresholds):
        return "REVIEW"
    if not all(0<=x<=1 for x in [*scores.values(),*thresholds.values()]):
        return "REVIEW"
    return "REVIEW" if any(scores[k]>=thresholds[k] for k in scores) else "ALLOW"
