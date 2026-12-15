import math


class TextClassifier:
    def __init__(self, pipeline=None):
        self.pipeline = pipeline

    @staticmethod
    def _review(reason, scores=None):
        return {"decision": "REVIEW", "reason": reason, "scores": scores or {}, "calibrated": False}

    def classify(self, text):
        if self.pipeline is None:
            return self._review("No validated model configured")
        try:
            scores = self.pipeline(text)
            if not isinstance(scores, dict) or not scores or not all(
                isinstance(k, str) and k.strip() and type(v) in (int, float)
                and math.isfinite(v) and 0 <= v <= 1 for k, v in scores.items()
            ):
                return self._review("Invalid model scores")
            return self._review("Policy calibration required", scores)
        except Exception:
            return self._review("Model inference failed")
