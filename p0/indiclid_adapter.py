"""Optional advisory first-stage IndicLID fastText adapter.

Only operator-reviewed local native/roman models; never downloads or loads pickle.
"""
import hashlib
import hmac
import math
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_MODEL_BYTES = 1024 * 1024 * 1024
CODES = {"eng": "en", "hin": "hi", "asm": "as", "ben": "bn", "guj": "gu",
         "kan": "kn", "kas": "ks", "kok": "kok", "mal": "ml", "mar": "mr",
         "nep": "ne", "ori": "or", "pan": "pa", "san": "sa", "snd": "sd",
         "tam": "ta", "tel": "te", "urd": "ur", "brx": "brx", "doi": "doi",
         "mai": "mai", "mni": "mni", "sat": "sat"}


class Artifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=4096)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class IndicManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    upstream: Literal["AI4Bharat/IndicLID"]
    release: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    license_review: str = Field(min_length=1, max_length=128)
    native: Artifact
    roman: Artifact


def load_verified(artifact: Artifact):
    path = Path(artifact.path)
    if not path.is_absolute() or path.suffix.lower() != ".bin" or path.is_symlink() or not path.is_file():
        raise ValueError("Expected trusted absolute local fastText file")
    if not 0 < path.stat().st_size <= MAX_MODEL_BYTES:
        raise ValueError("Model exceeds size budget")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if not hmac.compare_digest(digest, artifact.sha256):
        raise ValueError("Model digest mismatch")
    import fasttext
    return fasttext.load_model(str(path))


def script_route(content: str):
    if len(content) > 4096:
        return None
    letters = [c for c in content if c.isalpha()]
    if len(letters) < 10:
        return None
    latin = sum("LATIN" in unicodedata.name(c, "") for c in letters)
    # Do not guess on mixed-script content. Romanized Hindi is a candidate,
    # not a claim of reliable code-mixed language identification.
    if latin == len(letters):
        return "roman"
    if latin == 0:
        return "native"
    return None


class IndicLIDDetector:
    def __init__(self, native, roman):
        self.native = native
        self.roman = roman

    @classmethod
    def load(cls, manifest: Path):
        with manifest.open("rb") as stream:
            data = stream.read(32769)
        if len(data) > 32768:
            raise ValueError("Manifest too large")
        config = IndicManifest.model_validate_json(data)
        return cls(load_verified(config.native), load_verified(config.roman))

    def identify(self, content: str) -> dict | None:
        route = script_route(content)
        if route is None:
            return None
        model = self.roman if route == "roman" else self.native
        # Batch API avoids the older single-string NumPy conversion.
        labels, scores = model.predict([" ".join(content.split())], k=2)
        if len(labels) != 1 or len(scores) != 1 or len(labels[0]) != 2 or len(scores[0]) != 2:
            return None
        first, second = map(float, scores[0])
        if not all(math.isfinite(v) and 0 <= v <= 1.00001 for v in (first, second)):
            return None
        if first < 0.8 or first - second < 0.2:
            return None
        label = labels[0][0]
        if not label.startswith("__label__"):
            return None
        code, sep, script = label.removeprefix("__label__").partition("_")
        if not sep or code not in CODES or (script == "Latn") != (route == "roman"):
            return None
        if script not in {"Latn", "Deva", "Beng", "Gujr", "Knda", "Arab", "Mlym",
                          "Meti", "Orya", "Guru", "Olch", "Taml", "Telu", "Tamil", "Telg"}:
            return None
        return {"language": CODES[code], "upstream_label": label.removeprefix("__label__"),
                "score": min(first, 1.0), "stage": route, "advisory": True}

    def detect(self, content: str) -> str | None:
        result = self.identify(content)
        return result["language"] if result else None
