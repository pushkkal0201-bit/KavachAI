# External binary toxicity evaluation

**Status: harness implemented; GPU run and results pending.** This branch does not change runtime moderation or authorize automated decisions.

## Protocol

Use the exact Toxic-BERT model revision from the original Colab run, 4d6c22e74ba2fdd26bc4f7238f50766b045a0d94, and google/civil_comments (CC0; dataset revision resolved and recorded). The model card describes the original model as trained on the 2018 Toxic Comment Classification Challenge, and Civil Comments is the later Unintended Bias challenge dataset. This is an external dataset, not a proven training-disjoint corpus. Exact normalized text duplicates are excluded within and between the sampled validation and test splits, but this does not exclude near duplicates or overlap with pretraining.

Use 3,000 unique validation examples for calibration and policy threshold selection, 5,000 unique held-out test examples for reporting. Random sampling uses seed 42; label toxicity >= .5 as positive. Compare raw sigmoid and Platt-calibrated toxicity scores on the same test set. Report precision, recall, F1, ROC-AUC, average precision, Brier score and 15-bin expected calibration error. Candidate thresholds maximize empirical eligible coverage subject to <=5% observed conditional error and at least 50 samples per action on validation only. Test error can exceed this target. Long inputs exceeding 512 tokens are excluded from experimental automatic decisions, but their truncated scores remain in classifier metrics. An unsupported threshold abstains rather than inventing a cutoff.

No raw comments are emitted. This dataset includes offensive language and reflects annotator judgments. The protocol is binary and English-oriented; it is not a multilabel, fairness, multilingual or deployment safety audit. Do not promote thresholds automatically.

## Reproduction

From a fresh Colab T4 runtime with compatible torch, transformers, huggingface_hub, safetensors, pandas, pyarrow, numpy and scikit-learn, clone this repository and check out the evaluation branch (or its eventual merged commit). Run `python evaluation/run_external.py` and download `kavach_external_evaluation.json`. To reproduce the selected dataset version, pass `--dataset-revision <recorded SHA>`. No private data, tokens, model upload or paid API needed for public artifacts. Keep existing Colab runtime packages rather than downgrading them blindly.

Run CPU metric unit tests in an isolated environment: `cd evaluation && pip install -r requirements-test.txt && python -m pytest -q`. These do not download models or datasets. The full GPU run has not been executed in this change.

Sources:
- https://huggingface.co/unitary/toxic-bert
- https://huggingface.co/datasets/google/civil_comments
