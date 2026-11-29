import json

import pytest
from fastapi.testclient import TestClient

from main import app
from text_routing import LinguaDetector


def test_real_language_detector():
    pytest.importorskip("lingua")
    detector = LinguaDetector()
    assert detector.detect("Esta mañana compramos frutas frescas en el mercado de la ciudad.") == "es"
    assert detector.detect("123") is None


def make_local_onnx(directory, logit=0.0):
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("transformers")
    from onnx import TensorProto, helper

    (directory / "vocab.txt").write_text("[PAD]\n[UNK]\n[CLS]\n[SEP]\n[MASK]\nhello\n", encoding="utf-8")
    (directory / "config.json").write_text(json.dumps({
        "model_type": "bert", "max_position_embeddings": 64,
        "id2label": {"0": "risk"}, "label2id": {"risk": 0},
    }), encoding="utf-8")
    logits = helper.make_tensor("value", TensorProto.FLOAT, [1, 1], [logit])
    graph = helper.make_graph(
        [helper.make_node("Constant", [], ["logits"], value=logits)], "test",
        [helper.make_tensor_value_info("input_ids", TensorProto.INT64, [1, None])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 1])],
    )
    path = directory / "synthetic.onnx"
    onnx.save(helper.make_model(graph, ir_version=9, opset_imports=[helper.make_opsetid("", 17)]), path)
    return path


def test_local_onnx_runtime_and_api(tmp_path, monkeypatch):
    path = make_local_onnx(tmp_path)
    monkeypatch.setenv("KAVACH_MODEL_PATH", str(tmp_path))
    monkeypatch.setenv("KAVACH_ONNX_GRAPH", str(path))
    with TestClient(app) as client:
        response = client.post("/v1/moderate", json={"text": "Hello"})
        assert response.json()["scores"] == {"risk": 0.5}
        assert response.json()["decision"] == "REVIEW"
