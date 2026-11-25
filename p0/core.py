class TextClassifier:
    def __init__(self, pipeline=None):
        self.pipeline = pipeline

    def classify(self, text):
        if self.pipeline is None:
            return {"decision": "REVIEW", "reason": "No validated model configured"}
        return {"decision": "REVIEW", "model_output": self.pipeline(text), "reason": "Policy calibration required"}
