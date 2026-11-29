"""Local advisory image scores using a Transformers image checkpoint."""
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageOps

from artifacts import verify_file
from core import normalize_scores

ImageScorer = Callable[[Image.Image], dict[str, float]]


def load_image_scorer(path: Path, sha256: str | None) -> ImageScorer:
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

    if sha256 and not verify_file(path / "model.safetensors", sha256):
        raise ValueError("Image model digest mismatch")
    processor = AutoImageProcessor.from_pretrained(
        path, use_fast=False, local_files_only=True, trust_remote_code=False,
    )
    model = AutoModelForImageClassification.from_pretrained(
        path, local_files_only=True, trust_remote_code=False, use_safetensors=True,
    ).eval().cpu()
    if model.config.problem_type not in (None, "single_label_classification", "multi_label_classification"):
        raise ValueError("Unsupported image classification problem type")
    labels = [model.config.id2label[index] for index in range(model.config.num_labels)]

    def score(image: Image.Image) -> dict[str, float]:
        with ImageOps.exif_transpose(image) as oriented, oriented.convert("RGB") as rgb:
            batch = processor(images=rgb, return_tensors="pt")
        with torch.inference_mode():
            logits = model(**batch).logits
            if logits.shape != (1, len(labels)) or not torch.isfinite(logits).all():
                raise ValueError("Invalid image classification logits")
            if model.config.problem_type == "multi_label_classification":
                values = torch.sigmoid(logits[0])
            else:
                values = torch.softmax(logits[0], dim=-1)
        return normalize_scores([
            {"label": label, "score": value} for label, value in zip(labels, values.tolist())
        ], {})

    return score
