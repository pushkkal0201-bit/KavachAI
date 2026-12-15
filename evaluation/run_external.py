"""Run the external binary toxicity experiment on a trusted cloud GPU."""
import json
import platform
import hashlib
import time
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import torch
import transformers
import huggingface_hub
from huggingface_hub import dataset_info, hf_hub_download
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from evaluation import fit_calibrator, logit, metrics, choose_thresholds, selective_metrics

MODEL_ID = "unitary/toxic-bert"
MODEL_REV = "4d6c22e74ba2fdd26bc4f7238f50766b045a0d94"
DATA_ID = "google/civil_comments"
SEED, BATCH = 42, 32
CAL_N, TEST_N = 3000, 5000


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def sample(split, n, seen, revision):
    file = hf_hub_download(repo_id=DATA_ID, repo_type="dataset", revision=revision,
                           filename=f"data/{split}-00000-of-00001.parquet")
    df = pd.read_parquet(file, columns=["text", "toxicity"])
    df = df.dropna(subset=["text", "toxicity"])
    df = df[df["toxicity"].between(0,1) & df["text"].str.strip().ne("")].sample(frac=1, random_state=SEED)
    rows, duplicates = [], 0
    for text, toxicity in df.itertuples(index=False, name=None):
        key = hashlib.sha256(norm(text).encode()).hexdigest()
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        rows.append((text, int(toxicity >= .5), key))
        if len(rows) == n:
            break
    if len(rows) != n:
        raise RuntimeError("Not enough unique examples")
    return rows, duplicates


@torch.inference_mode()
def infer(rows, tokenizer, model, idx):
    scores, eligible = [], []
    start = time.perf_counter()
    for i in range(0, len(rows), BATCH):
        texts = [r[0] for r in rows[i:i+BATCH]]
        lengths = tokenizer(texts, truncation=False, add_special_tokens=True, return_length=True, verbose=False)["length"]
        eligible.extend(l <= 512 for l in lengths)
        inputs = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=512).to("cuda")
        scores.extend(torch.sigmoid(model(**inputs).logits[:,idx]).cpu().tolist())
        if i % (BATCH*20) == 0:
            print(f"Processed {min(i+BATCH,len(rows))}/{len(rows)}")
    torch.cuda.synchronize()
    return np.array([r[1] for r in rows]), np.array(scores), np.array(eligible), time.perf_counter()-start


def run():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-revision", help="Immutable dataset revision from a prior report")
    parser.add_argument("--output", default="kavach_external_evaluation.json")
    args = parser.parse_args()
    if not torch.cuda.is_available():
        raise RuntimeError("Use a cloud GPU runtime such as Colab T4")
    data_rev = dataset_info(DATA_ID, revision=args.dataset_revision).sha
    seen = set()
    cal, cal_dup = sample("validation", CAL_N, seen, data_rev)
    test, test_dup = sample("test", TEST_N, seen, data_rev)
    assert not ({r[2] for r in cal} & {r[2] for r in test})
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REV, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID, revision=MODEL_REV, trust_remote_code=False, use_safetensors=True).to("cuda").eval()
    label = [i for i, name in model.config.id2label.items() if name == "toxic"]
    if len(label) != 1:
        raise ValueError("Unexpected label mapping")
    cy, cp, ce, cs = infer(cal, tokenizer, model, label[0])
    ty, tp, te, ts = infer(test, tokenizer, model, label[0])
    calibrator = fit_calibrator(cy, cp)
    cc = calibrator.predict_proba(logit(cp))[:,1]
    tc = calibrator.predict_proba(logit(tp))[:,1]
    thresholds = choose_thresholds(cy, cc, ce)
    report = {
        "scope": "External binary toxicity evaluation, experimental calibration and review routing; no production safety guarantee or verified training-data deduplication",
        "model_id": MODEL_ID, "model_revision": MODEL_REV,
        "dataset_id": DATA_ID, "dataset_revision": data_rev, "seed": SEED, "batch_size": BATCH,
        "label_rule": "toxicity annotation >= 0.5",
        "split_rule": "random validation and test samples; normalized text SHA256 deduplicated across sampled sets",
        "duplicates_skipped": {"validation":cal_dup,"test":test_dup},
        "sample_digest": {"validation":hashlib.sha256("".join(r[2] for r in cal).encode()).hexdigest(),"test":hashlib.sha256("".join(r[2] for r in test).encode()).hexdigest()},
        "versions": {"python":platform.python_version(),"torch":torch.__version__,"transformers":transformers.__version__,"hub":huggingface_hub.__version__,"sklearn":sklearn.__version__,"numpy":np.__version__,"pandas":pd.__version__},
        "hardware":torch.cuda.get_device_name(0), "inference_seconds":{"validation":cs,"test":ts},
        "truncated": {"validation":int((~ce).sum()),"test":int((~te).sum())},
        "calibration": {"method":"Platt logistic regression on clipped logits", "coefficient":float(calibrator.coef_[0,0]),"intercept":float(calibrator.intercept_[0])},
        "test_raw":metrics(ty,tp), "test_calibrated":metrics(ty,tc),
        "experimental_thresholds":thresholds,
        "validation_policy":selective_metrics(cy,cc,ce,thresholds),
        "test_policy":selective_metrics(ty,tc,te,thresholds)
    }
    Path(args.output).write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__ == "__main__":
    run()
