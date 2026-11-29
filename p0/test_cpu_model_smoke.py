"""Real adapter compatibility with tiny generated checkpoints; no accuracy claims."""
import pytest

from advanced import load_local_classifier
from image_inference import load_image_scorer


def test_transformers_local_text_adapter(tmp_path):
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    torch.manual_seed(11)
    torch.set_num_threads(1)
    (tmp_path / "vocab.txt").write_text(
        "[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\nhello\n", encoding="utf-8"
    )
    config = transformers.BertConfig(
        vocab_size=6, hidden_size=16, num_hidden_layers=1,
        num_attention_heads=2, intermediate_size=32,
        max_position_embeddings=64, num_labels=2,
        problem_type="multi_label_classification",
        id2label={0: "risk_a", 1: "risk_b"},
        label2id={"risk_a": 0, "risk_b": 1},
    )
    model = transformers.BertForSequenceClassification(config)
    model.save_pretrained(tmp_path, safe_serialization=True)
    scorer = load_local_classifier(str(tmp_path), "cpu")
    scores = {item["label"]: item["score"] for item in scorer("hello")}
    assert set(scores) == {"risk_a", "risk_b"}
    assert all(0 <= value <= 1 for value in scores.values())


def test_transformers_local_image_adapter(tmp_path):
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers")
    from PIL import Image

    torch.manual_seed(12)
    torch.set_num_threads(1)
    config = transformers.ViTConfig(
        image_size=16, patch_size=8, num_channels=3,
        hidden_size=16, num_hidden_layers=1, num_attention_heads=2,
        intermediate_size=32, num_labels=2,
        id2label={0: "class_a", 1: "class_b"},
        label2id={"class_a": 0, "class_b": 1},
    )
    model = transformers.ViTForImageClassification(config)
    model.save_pretrained(tmp_path, safe_serialization=True)
    transformers.ViTImageProcessor(
        size={"height": 16, "width": 16}
    ).save_pretrained(tmp_path)
    scorer = load_image_scorer(tmp_path, None)
    with Image.new("RGB", (16, 16), (80, 120, 160)) as image:
        scores = scorer(image)
    assert set(scores) == {"class_a", "class_b"}
    assert sum(scores.values()) == pytest.approx(1.0, abs=1e-5)
