import hashlib

import pytest

from indiclid_adapter import Artifact, IndicLIDDetector, load_verified, script_route
from text_routing import TextRouter


class Fixture:
    def __init__(self, label, score=0.95):
        self.label = label
        self.score = score

    def predict(self, rows, k):
        assert k == 2 and len(rows) == 1
        return [[self.label, "__label__other"]], [[self.score, 0.04]]


def test_candidate_routes_and_abstention():
    detector = IndicLIDDetector(Fixture("__label__hin_Deva"), Fixture("__label__hin_Latn"))
    assert detector.detect("आज मौसम बहुत अच्छा है") == "hi"
    assert detector.identify("aaj mausam bahut accha hai")["upstream_label"] == "hin_Latn"
    assert detector.detect("hello नमस्ते everyone") is None
    assert script_route("123") is None
    assert IndicLIDDetector(Fixture("__label__hin_Deva"), Fixture("__label__hin_Latn", 0.5)).detect("aaj mausam accha hai") is None
    assert TextRouter(detector, {}).classify("aaj mausam bahut accha hai", []).moderation["decision"] == "REVIEW"


def test_digest_rejected_before_loading(tmp_path):
    path = tmp_path / "test.bin"
    path.write_bytes(b"not a model")
    with pytest.raises(ValueError, match="digest"):
        load_verified(Artifact(path=str(path), sha256="0" * 64))


def test_real_fasttext_cpu_local(tmp_path):
    pytest.importorskip("fasttext")
    import fasttext
    path = tmp_path / "fixture.txt"
    # Synthetic training corpus only: tests local artifact and runtime plumbing.
    path.write_text(("__label__hin_Latn aaj mausam accha hai\n"
                     "__label__eng_Latn the weather is pleasant today\n") * 50, encoding="utf-8")
    vectors = tmp_path / "vectors.txt"
    words = "aaj mausam accha hai the weather is pleasant today".split()
    rows = [f"{word} {'1 0' if index < 4 else '0 1'}" for index, word in enumerate(words)]
    vectors.write_text("9 2\n" + "\n".join(rows) + "\n", encoding="utf-8")
    model = fasttext.train_supervised(
        input=str(path), pretrainedVectors=str(vectors), epoch=10, lr=0.05, dim=2,
        thread=1, verbose=0, bucket=100, seed=42, lrUpdateRate=10,
    )
    binary = tmp_path / "fixture.bin"
    model.save_model(str(binary))
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    loaded = load_verified(Artifact(path=str(binary), sha256=digest))
    detector = IndicLIDDetector(loaded, loaded)
    assert detector.detect("aaj mausam accha hai") == "hi"
    assert detector.detect("the weather is pleasant today") == "en"
