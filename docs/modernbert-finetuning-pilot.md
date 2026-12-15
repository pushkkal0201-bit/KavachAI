# ModernBERT fine-tuning pilot

Status: standalone Colab notebook prepared for maintainer execution; no model training or new measured results yet. This commit records the protocol and reusable sampling helper/tests, not the notebook or trained weights. No runtime policy changes.

## Goal
Improve useful automatic coverage at the existing conservative toxicity risk constraints, rather than merely maximize classification accuracy.

## Data and training
Use pinned google/civil_comments revision f2970eb3a55777454c94069077cc8d9b5866312d, seed 42, toxicity >= 0.5 as positive. Reconstruct all four prior samples and verify their recorded digests. Reserve a third, fresh 5,000-example test sample, excluding exact normalized hashes of the original calibration (3,000), policy selection (5,000), and both historical tests (5,000 each). Select 6,000 distinct training examples from the train partition (4,500 negative, 1,500 positive), excluding all 23,000 reserved hashes. The enriched training prevalence is intentional. Exact hash deduplication does not exclude near duplicates or pretraining overlap.

Fine-tune answerdotai/ModernBERT-base (Apache-2.0; immutable revision resolved and recorded) with a single newly initialized toxicity sigmoid head. One fixed epoch, AdamW 2e-5, weight decay 0.01, 256-token training length, batch size 8, accumulation 4, FP16 autocast with float32 loss, gradient clipping and warmup/decay. Save local safetensors weights before comparison; no automatic publication. The base model is not trained from scratch.

## Comparison
Pinned Toxic-BERT and fine-tuned candidate each fit Platt calibration on the same original calibration sample and choose thresholds on the same validation-only selection sample. Use 512-token scoring and abstain on overlength inputs; tokenizer-specific eligibility can differ. Freeze both policies before scoring the new 5,000 test examples. Compare raw/calibrated F1, ROC-AUC, average precision, Brier, ECE, toxicity release and automatic coverage. Retain the four prior risk limits and fixed search grid. Use exact one-sided binomial upper bounds with alpha=.05/8 across the two policies and four reported risk rates; absent actions have undefined conditional rates. New test is not a tuning set. Neither model is authorized for deployment.

Notebook output: kavach_modernbert_report.json, local checkpoint kavach_modernbert_pilot. No private data, no automatic Hugging Face upload. Preserve attribution and license before publishing. Actual GPU execution, runtime package compatibility, memory fit, training outcome and model comparison remain unverified. Local evaluation/sampling tests: 18 passed.

Sources:
- https://huggingface.co/answerdotai/ModernBERT-base
- https://huggingface.co/datasets/google/civil_comments
