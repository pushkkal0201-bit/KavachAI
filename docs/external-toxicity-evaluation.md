# External binary toxicity evaluation

**Status: maintainer-supplied Colab GPU run completed; experimental policy rejected for deployment.** This branch does not change runtime moderation or authorize automated decisions.

## Protocol

Use the exact Toxic-BERT model revision from the original Colab run, 4d6c22e74ba2fdd26bc4f7238f50766b045a0d94, and google/civil_comments (CC0; dataset revision resolved and recorded). The model card describes the original model as trained on the 2018 Toxic Comment Classification Challenge, and Civil Comments is the later Unintended Bias challenge dataset. This is an external dataset, not a proven training-disjoint corpus. Exact normalized text duplicates are excluded within and between the sampled validation and test splits, but this does not exclude near duplicates or overlap with pretraining.

Use 3,000 unique validation examples for calibration and policy threshold selection, 5,000 unique held-out test examples for reporting. Random sampling uses seed 42; label toxicity >= .5 as positive. Compare raw sigmoid and Platt-calibrated toxicity scores on the same test set. Report precision, recall, F1, ROC-AUC, average precision, Brier score and 15-bin expected calibration error. Candidate thresholds maximize empirical eligible coverage subject to <=5% observed conditional error and at least 50 samples per action on validation only. Test error can exceed this target. Long inputs exceeding 512 tokens are excluded from experimental automatic decisions, but their truncated scores remain in classifier metrics. An unsupported threshold abstains rather than inventing a cutoff.

No raw comments are emitted. This dataset includes offensive language and reflects annotator judgments. The protocol is binary and English-oriented; it is not a multilabel, fairness, multilingual or deployment safety audit. Do not promote thresholds automatically.

## Reproduction

From a fresh Colab T4 runtime with compatible torch, transformers, huggingface_hub, safetensors, pandas, pyarrow, numpy and scikit-learn, clone this repository and check out the evaluation branch (or its eventual merged commit). Run `python evaluation/run_external.py` and download `kavach_external_evaluation.json`. To reproduce the selected dataset version, pass `--dataset-revision <recorded SHA>`. No private data, tokens, model upload or paid API needed for public artifacts. Keep existing Colab runtime packages rather than downgrading them blindly.

Run CPU metric unit tests in an isolated environment: `cd evaluation && pip install -r requirements-test.txt && python -m pytest -q`. These do not download models or datasets. The maintainer executed the GPU notebook separately; its aggregate report is recorded below. The repository CLI was not independently rerun.

Sources:
- https://huggingface.co/unitary/toxic-bert
- https://huggingface.co/datasets/google/civil_comments

## Observed results — 2026-12-15

Source: [maintainer-supplied Colab JSON report](../evaluation/results/civil-comments-t4-2026-12-15.json), transcribed without altering its reported values (JSON formatting normalized). The recorded notebook uses Transformers 5.24.1 and Tesla T4. This is a single external binary toxicity run, not proof of training disjointness or independent reproduction of the repository CLI.

| Test metric | Raw sigmoid | Platt calibrated |
|---|---:|---:|
| Precision at 0.5 | 0.642570 | 0.674419 |
| Recall at 0.5 | 0.409207 | 0.370844 |
| F1 at 0.5 | 0.500000 | 0.478548 |
| ROC-AUC | 0.928317 | 0.928317 |
| Average precision | 0.573727 | 0.573727 |
| Brier | 0.048833 | 0.047295 |
| ECE (15 bins) | 0.024968 | 0.012779 |

ECE fell 48.82% relative and Brier fell 3.15% relative, but fixed-threshold F1 and recall fell. This does not establish better classification or fairness. Validation and test inference took 39.03 s and 75.42 s respectively; six duplicate test candidates were skipped and no sampled inputs were truncated. The test set contains 391 positive labels among 5,000 examples (7.82%).

### Policy rejection

Validation selected allow_max=0.47 and no supported block threshold. On test, 4,755 examples were allowed, 245 reviewed and none blocked. Of the 391 positives, 232 were allowed (59.34% false-negative release rate); only 159 positives were reviewed. The conditional error among allowed items (4.88%) masks the high release rate because positives are uncommon. Neither an empirical conditional error target nor lower ECE justifies automatic approval. **Do not promote these thresholds.** Runtime remains REVIEW-only.

### Next experiment

Use validation-only threshold selection that simultaneously constrains toxic release rate and benign blocking rate, reports conditional errors and coverage, requires minimum support, and uses conservative uncertainty bounds. Compare against all-REVIEW and recall-oriented baselines. Reserve a fresh untouched evaluation sample for any decisions informed by these test results; the original 5,000 examples remain a historical benchmark. Evaluate categories and language slices before considering runtime enforcement. All thresholds are research candidates until explicitly validated.
