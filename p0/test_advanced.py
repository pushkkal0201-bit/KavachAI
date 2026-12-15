from core import TextClassifier

def test_uncalibrated_model():
    assert TextClassifier(lambda text:[{"label":"safe","score":.99}]).classify("hello")["decision"]=="REVIEW"


def test_local_adapter_preserves_independent_sigmoid_scores(monkeypatch):
    import sys
    from types import SimpleNamespace
    import pytest
    torch = pytest.importorskip("torch")
    from advanced import load_local_classifier

    class Model:
        config = SimpleNamespace(id2label={0: "toxic", 1: "insult"}, num_labels=2)

        def eval(self):
            return self

        def __call__(self, **inputs):
            return SimpleNamespace(logits=torch.tensor([[2.0, 2.0]]))

    def load_tokenizer(path, **kwargs):
        assert kwargs["local_files_only"] and not kwargs["trust_remote_code"]
        return lambda *args, **kw: {"input_ids": torch.tensor([[1, 2]])}

    def load_model(path, **kwargs):
        assert kwargs["local_files_only"] and not kwargs["trust_remote_code"] and kwargs["use_safetensors"]
        return Model()

    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=load_tokenizer),
        AutoModelForSequenceClassification=SimpleNamespace(from_pretrained=load_model),
        pipeline=lambda *a, **kw: lambda text: [{"label": "toxic", "score": .5}],
    ))
    scores = load_local_classifier("local-model")("example")
    assert scores == pytest.approx({"toxic": .880797, "insult": .880797})
