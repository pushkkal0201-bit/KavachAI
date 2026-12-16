# ModernBERT fine-tuning pilot

Status: maintainer-supplied Colab training and comparative evaluation completed; candidate not promoted. This commit records the protocol and reusable sampling helper/tests, not the notebook or trained weights. No runtime policy changes.

## Goal
Improve useful automatic coverage at the existing conservative toxicity risk constraints, rather than merely maximize classification accuracy.

## Data and training
Use pinned google/civil_comments revision f2970eb3a55777454c94069077cc8d9b5866312d, seed 42, toxicity >= 0.5 as positive. Reconstruct all four prior samples and verify their recorded digests. Reserve a third, fresh 5,000-example test sample, excluding exact normalized hashes of the original calibration (3,000), policy selection (5,000), and both historical tests (5,000 each). Select 6,000 distinct training examples from the train partition (4,500 negative, 1,500 positive), excluding all 23,000 reserved hashes. The enriched training prevalence is intentional. Exact hash deduplication does not exclude near duplicates or pretraining overlap.

Fine-tune answerdotai/ModernBERT-base (Apache-2.0; immutable revision resolved and recorded) with a single newly initialized toxicity sigmoid head. One fixed epoch, AdamW 2e-5, weight decay 0.01, 256-token training length, batch size 8, accumulation 4, FP16 autocast with float32 loss, gradient clipping and warmup/decay. Save local safetensors weights before comparison; no automatic publication. The base model is not trained from scratch.

## Comparison
Pinned Toxic-BERT and fine-tuned candidate each fit Platt calibration on the same original calibration sample and choose thresholds on the same validation-only selection sample. Use 512-token scoring and abstain on overlength inputs; tokenizer-specific eligibility can differ. Freeze both policies before scoring the new 5,000 test examples. Compare raw/calibrated F1, ROC-AUC, average precision, Brier, ECE, toxicity release and automatic coverage. Retain the four prior risk limits and fixed search grid. Use exact one-sided binomial upper bounds with alpha=.05/8 across the two policies and four reported risk rates; absent actions have undefined conditional rates. New test is not a tuning set. Neither model is authorized for deployment.

Notebook output: kavach_modernbert_report.json, local checkpoint kavach_modernbert_pilot. No private data, no automatic Hugging Face upload. Preserve attribution and license before publishing. Maintainer-supplied report records successful GPU execution; independent reproduction and checkpoint persistence remain unverified. Local evaluation/sampling tests: 18 passed.

Sources:
- https://huggingface.co/answerdotai/ModernBERT-base
- https://huggingface.co/datasets/google/civil_comments

## Measured pilot results — 2026-12-15

Source: [uploaded aggregate JSON](../evaluation/results/modernbert-pilot-t4-2026-12-15.json). Both models evaluated on the same new 5,000-example sample (405 positive); historical sample digests were verified according to the report. Model training: 6,000 examples, one epoch, 185 optimizer updates, three skipped updates, 102.31 seconds, mean loss 0.446665. No checkpoint bytes were supplied; this is an aggregate report, not a model release.

| Metric | Toxic-BERT | ModernBERT pilot |
|---|---:|---:|
| Raw precision | 0.749064 | 0.389063 |
| Raw recall | 0.493827 | 0.614815 |
| Raw F1 | 0.595238 | 0.476555 |
| ROC-AUC | 0.938628 | 0.879826 |
| Average precision | 0.684998 | 0.503801 |
| Calibrated F1 | 0.585139 | 0.382514 |
| Calibrated Brier | 0.041714 | 0.054188 |
| Calibrated ECE | 0.014558 | 0.010095 |
| Test inference seconds | 62.93 | 93.85 |
| Automatic coverage | 39.16% | 18.72% |
| Toxic release events | 3/405 | 2/405 |
| Toxic release upper bound | 2.61% | 2.20% |
| Review count | 3042 | 4064 |

Both policies chose allow_max=0.01, no block threshold. Both met the three applicable study risk limits, but block conditional error remains undefined. Candidate's one fewer released toxic example does not establish superiority; paired predictions and multiple training seeds are unavailable. Candidate reviewed 1,022 additional items and had lower discrimination, calibrated F1, and throughput in this run. Its lower ECE does not compensate for the worse Brier score and ranking performance.

Decision: retain Toxic-BERT as reference; do not promote ModernBERT or enable runtime authorization. The pilot is an informative negative result. Training on a small enriched sample for one epoch, length mismatch, and optimization stability are hypotheses, not proven causes. Next controlled experiment: increase training data, reserve a separate model-development validation partition, compare multiple epochs and seeds using validation only, use numerically stable training, compare risk-coverage curves, and reserve a new untouched test sample after candidate selection. This observed test set is historical, not a tuning set. No production or multilingual safety claim.

Follow-up: [ModernBERT V2 controlled experiment](modernbert-finetuning-v2.md) records the next held-out comparison; pilot results above remain unchanged.
