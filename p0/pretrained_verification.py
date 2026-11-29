"""Explicit, pinned pretrained CPU evidence on harmless synthetic fixtures."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from audio_model import AudioModelManifest
from checkpoint_parity import REVISION, WEIGHTS_SHA256

TEXT = "unitary/toxic-bert"
IMAGE = "Falconsai/nsfw_image_detection"
IMAGE_REVISION = "96cb0d0342c7afb80cab76ecc58b265fa44da256"
IMAGE_DIGEST = "97b2ce64ec146884b37f98ee7944ca4891aa72f6827dc0cb10684a1cbecd5830"
AUDIO = "Systran/faster-whisper-tiny"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(repo, revision, filenames, destination, expected):
    from huggingface_hub import hf_hub_download

    destination.mkdir(parents=True, exist_ok=False)
    observed = {}
    for name in filenames:
        source = Path(hf_hub_download(repo_id=repo, revision=revision, filename=name, token=False))
        path = destination / name
        shutil.copyfile(source, path)
        observed[name] = digest(path)
        if name in expected and observed[name] != expected[name]:
            raise ValueError("Pinned model digest mismatch")
    return {"repo": repo, "revision": revision, "sha256": observed}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    report = {"fixture_kind": "synthetic_benign", "production_approved": False,
              "python": sys.version.split()[0], "runtime_versions": {
                  name: version(name) for name in ("torch", "transformers", "onnx",
                                                   "onnxruntime", "faster-whisper", "ctranslate2")
              }, "checks": {}}
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    manifest_path = Path(__file__).resolve().parent / "models" / "whisper-tiny.json"
    manifest = AudioModelManifest.load(manifest_path)
    for name in ("text", "image", "audio"):
        started = perf_counter()
        check = {"status": "failed"}
        try:
            local = workspace / name
            if name == "text":
                check["artifact"] = fetch(TEXT, REVISION,
                    ["config.json", "vocab.txt", "tokenizer_config.json", "special_tokens_map.json", "model.safetensors"],
                    local, {"model.safetensors": WEIGHTS_SHA256})
                # The parity command loads both real CPU adapters and checks all six labels.
                result = subprocess.run([sys.executable, "checkpoint_parity.py", str(local),
                                         str(workspace / "text.onnx")], env=env,
                                        capture_output=True, text=True, timeout=900, check=True)
                check["parity"] = json.loads(result.stdout)
                if not check["parity"]["passed"]:
                    raise ValueError("Parity check failed")
            elif name == "image":
                check["artifact"] = fetch(IMAGE, IMAGE_REVISION,
                    ["config.json", "preprocessor_config.json", "model.safetensors"],
                    local, {"model.safetensors": IMAGE_DIGEST})
                from PIL import Image, ImageDraw
                from image_inference import load_image_scorer
                scorer = load_image_scorer(local, IMAGE_DIGEST)
                with Image.new("RGB", (320, 240), "skyblue") as image:
                    ImageDraw.Draw(image).rectangle((0, 180, 320, 240), fill="seagreen")
                    infer_started = perf_counter()
                    scores = scorer(image)
                    check["inference_seconds"] = perf_counter() - infer_started
                if set(scores) != {"normal", "nsfw"} or abs(sum(scores.values()) - 1) >= 1e-5:
                    raise ValueError("Unexpected image score contract")
                check["labels"] = sorted(scores)
            else:
                check["artifact"] = fetch(AUDIO, manifest.revision, list(manifest.files), local, manifest.files)
                manifest.verify(local)
                result = subprocess.run([sys.executable, "audio_smoke.py"], env=dict(env,
                    KAVACH_AUDIO_MODEL_PATH=str(local), KAVACH_AUDIO_MODEL_MANIFEST=str(manifest_path)),
                    capture_output=True, text=True, timeout=180, check=True)
                # Preserve only measured summary, not the transcript.
                data = json.loads(result.stdout)
                check["job_wall_seconds"] = data["job_wall_seconds"]
                check["coverage"] = data["result"]["coverage"]
                check["language"] = data["result"]["language"]
            check["status"] = "passed"
        except (Exception,) as error:
            check["error_type"] = type(error).__name__
            # No raw request or transcript in diagnostics.
        finally:
            check["total_seconds_including_setup"] = perf_counter() - started
            report["checks"][name] = check
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if any(item["status"] != "passed" for item in report["checks"].values()):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
