"""Text moderation with conservative fallback and no raw input in results."""
import re

from typing import Any, Literal, Protocol

from typing_extensions import TypedDict

from intelligence import evaluate, probability, validate_policy

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\s.-]?){10,15}(?!\w)")


class ModerationResult(TypedDict):
    decision: Literal["ALLOW", "REVIEW", "BLOCK"]
    scores: dict[str, float]
    signals: list[str]
    matched_labels: list[str]
    reason: str


def privacy_signals(text: str) -> list[str]:
    return [name for name, pattern in (("possible_email", EMAIL), ("possible_phone", PHONE))
            if pattern.search(text)]


def normalize_scores(output: Any, mapping: dict[str, str]) -> dict[str, float]:
    if isinstance(output, list) and len(output) == 1 and isinstance(output[0], list):
        output = output[0]
    if not isinstance(output, list) or not output:
        raise ValueError("Invalid classifier output")
    scores = {}
    for item in output:
        if not isinstance(item, dict):
            raise ValueError("Invalid score entry")
        label, score = item.get("label"), item.get("score")
        if not isinstance(label, str) or not label or score is None or not probability(score):
            raise ValueError("Invalid or duplicate score")
        category = mapping.get(label, label)
        if category in scores:
            raise ValueError("Duplicate score category")
        scores[category] = float(score)
    return scores


class ModelAdapter(Protocol):
    def __call__(self, content: str, /) -> object: ...


class TextClassifier:
    def __init__(
        self, pipeline: ModelAdapter | None = None, policy: dict | None = None, *, advisory: bool = False,
    ):
        self.pipeline = pipeline
        self.policy = policy
        self.advisory = advisory
        if policy is not None:
            validate_policy(policy)

    @staticmethod
    def review(text: str, reason: str) -> ModerationResult:
        return {"decision": "REVIEW", "scores": {}, "signals": privacy_signals(text),
                "matched_labels": [], "reason": reason}

    def classify(self, text: str) -> ModerationResult:
        result = self.review(text, "No validated model configured")
        if self.pipeline is None:
            return result
        try:
            mapping = self.policy.get("label_map", {}) if self.policy else {}
            scores = normalize_scores(self.pipeline(text), mapping)
            result["scores"] = scores
            if self.policy is None:
                result["reason"] = "Policy calibration required"
                return result
            decision, matched = evaluate(scores, self.policy)
            result["decision"] = decision
            result["matched_labels"] = matched
            result["reason"] = "Configured policy evaluated"
            if not set(self.policy["labels"]).issubset(scores):
                result["reason"] = "Required model labels missing"
            if self.advisory and decision != "REVIEW":
                result["decision"] = "REVIEW"
                result["reason"] = "Model enforcement approval required"
            if result["decision"] == "ALLOW" and result["signals"]:
                result["decision"] = "REVIEW"
                result["reason"] = "Possible personal information"
            return result
        except Exception:
            return self.review(text, "Inference or policy unavailable")
            return result
