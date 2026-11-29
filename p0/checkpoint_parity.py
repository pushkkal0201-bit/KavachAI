"""Compare CPU Transformers and ONNX scores for the pinned toxic-bert checkpoint."""
import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

from advanced import load_local_classifier, load_onnx_classifier
from artifacts import verify_file
from core import normalize_scores

REVISION = "4d6c22e74ba2fdd26bc4f7238f50766b045a0d94"
WEIGHTS_SHA256 = "2c272885d24138df70bff1b3cd944a999bd6b41dad33209730aa8ba074f6ad09"
LABELS = {"toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"}
EXAMPLES = {
    "short": "Thanks!",
    "sentence": "Thanks for sharing the meeting notes.",
    "multiple_sentences": "The community garden opens on Saturday. Please bring a reusable water bottle.",
    "unicode": "The café serves tea and crème brûlée.",
    "longer": "The quarterly planning meeting starts at ten. " * 30,
}
ABSOLUTE_TOLERANCE = 1e-5


def export_checkpoint(snapshot: Path, graph: Path) -> None:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    model = AutoModelForSequenceClassification.from_pretrained(
        snapshot, local_files_only=True, trust_remote_code=False, use_safetensors=True,
        attn_implementation="eager",
    ).eval().cpu()
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False)

    class Logits(torch.nn.Module):
        def __init__(self, classifier: torch.nn.Module) -> None:
            super().__init__()
            self.classifier = classifier

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.classifier(
                input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids,
            ).logits

    names = ["input_ids", "attention_mask", "token_type_ids"]
    sample = tokenizer(EXAMPLES["sentence"], return_tensors="pt")
    torch.set_num_threads(1)
    with torch.inference_mode():
        torch.onnx.export(
            Logits(model), tuple(sample[name] for name in names), str(graph),
            input_names=names, output_names=["logits"],
            dynamic_axes={name: {1: "sequence_length"} for name in names},
            opset_version=17, dynamo=False,
        )


def run(snapshot: Path, graph: Path) -> dict:
    if not verify_file(snapshot / "model.safetensors", WEIGHTS_SHA256):
        raise ValueError("Pinned checkpoint weights digest mismatch")
    if graph.exists():
        raise FileExistsError("Choose a new path for the ONNX export")
    export_checkpoint(snapshot, graph)
    transformers = load_local_classifier(str(snapshot))
    onnx = load_onnx_classifier(str(snapshot), str(graph), "sigmoid")
    examples = {}
    for name, text in EXAMPLES.items():
        reference = normalize_scores(transformers(text), {})
        candidate = normalize_scores(onnx(text), {})
        if reference.keys() != LABELS or candidate.keys() != LABELS:
            raise ValueError("Checkpoint must return all six expected labels")
        examples[name] = {
            label: abs(reference[label] - candidate[label]) for label in sorted(LABELS)
        }
    max_error = max(error for scores in examples.values() for error in scores.values())
    with graph.open("rb") as stream:
        graph_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "checkpoint": "unitary/toxic-bert",
        "revision": REVISION,
        "weights_sha256": WEIGHTS_SHA256,
        "onnx_sha256": graph_sha256,
        "runtime_versions": {name: version(name) for name in ("torch", "transformers", "onnx", "onnxruntime")},
        "fixture_kind": "synthetic_benign",
        "absolute_tolerance": ABSOLUTE_TOLERANCE,
        "max_absolute_error": max_error,
        "absolute_error_by_fixture_and_label": examples,
        "passed": max_error <= ABSOLUTE_TOLERANCE,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("graph", type=Path, help="New local path for the generated ONNX graph")
    args = parser.parse_args()
    report = run(args.snapshot, args.graph)
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
