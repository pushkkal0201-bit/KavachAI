"""Text moderation with conservative fallback and no raw input in results."""
import re

from intelligence import evaluate, probability, validate_policy

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\s.-]?){10,15}(?!\w)")


def privacy_signals(text):
    return [name for name, pattern in (("possible_email", EMAIL), ("possible_phone", PHONE))
            if pattern.search(text)]


def normalize_scores(output):
    if isinstance(output, list) and len(output) == 1 and isinstance(output[0], list):
        output = output[0]
    if not isinstance(output, list) or not output:
        raise ValueError("Invalid classifier output")
    scores = {}
    for item in output:
        if not isinstance(item, dict):
            raise ValueError("Invalid score entry")
        label, score = item.get("label"), item.get("score")
        if not isinstance(label, str) or not label or label in scores or not probability(score):
            raise ValueError("Invalid or duplicate score")
        scores[label] = score
    return scores


class TextClassifier:
    def __init__(self, pipeline=None, policy=None):
        self.pipeline = pipeline
        self.policy = policy
        if policy is not None:
            validate_policy(policy)

    def classify(self, text):
        signals = privacy_signals(text)
        result = {"decision": "REVIEW", "scores": {}, "signals": signals,
                  "matched_labels": [], "reason": "No validated model configured"}
        if self.pipeline is None:
            return result
        try:
            scores = normalize_scores(self.pipeline(text))
            result["scores"] = scores
            if self.policy is None:
                result["reason"] = "Policy calibration required"
                return result
            decision, matched = evaluate(scores, self.policy)
            result.update(decision=decision, matched_labels=matched,
                          reason="Configured policy evaluated")
            if not set(self.policy["labels"]).issubset(scores):
                result["reason"] = "Required model labels missing"
            if decision == "ALLOW" and signals:
                result.update(decision="REVIEW", reason="Possible personal information")
            return result
        except Exception:
            result.update(decision="REVIEW", scores={}, reason="Inference or policy unavailable")
            return result
