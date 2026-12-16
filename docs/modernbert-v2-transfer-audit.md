# Frozen V2 transfer and identity-mention audit — 2026-12-16

Status: maintainer-provided Colab run completed. The V2 toxicity checkpoint remains a research candidate; **do not authorize the existing ALLOW/REVIEW policy for user prompts or live enforcement**. This is a material negative transfer result. Aggregate checks independently reproduce reported binomial bounds and paired point differences, not GPU predictions or bootstrap intervals.

## Protocol
- [Notebook](../evaluation/notebooks/KavachAI_V2_Transfer_and_Fairness_Audit.ipynb) and [aggregate result](../evaluation/results/modernbert-v2-transfer-audit-t4-2026-12-16.json).
- V2 weights SHA-256 verified in the reported Colab run: `45cffb70ee3092e1c8f12b447037739bfcdc4feda821bf0af8404c48158e72df`. The report's frozen candidate and baseline Platt coefficients and ALLOW threshold 0.01 match the V2 experiment. No recalibration, new thresholds or retraining. No supported BLOCK threshold; overlength examples are ineligible for release.
- Reconstruct the prior Civil Comments training and evaluation samples (72,000 normalized exact-text hashes), verify digests, exclude overlaps in fresh samples. Near duplicates and pretrained model overlap are not excluded.
- ToxicChat 0124 test: `29df8e4dba60e1f4af4b4075c0705c5b313548a8`, 5,083 initial rows; after exclusions and normalized deduplication, 4,890 rows (354 positive), with 2,729 human-annotated rows (354 positive). Primary scope is human-annotated prompts; full sample is secondary. Dataset annotations, prevalence and task differ from Civil Comments. Noncommercial research only (CC-BY-NC-4.0).
- WILDS CivilComments processed community mirror: `c227534cc0a34cf21db6a0bf0edd0f9050c8b305`, test split 132,730 rows, 11,147 prior overlaps removed, 121,438 eligible unique rows after conflict and duplicate removal. Deterministically sample 8,000 (916 positive). This is another sample from the same underlying corpus family, not independent-domain transfer. Eight overlapping identity-mention indicators and a none-of-eight slice; group membership describes text mentions, not individual authors' demographic attributes.
- Pair-bootstrap 500 replicates for descriptive 95% intervals of point differences. Exact one-sided binomial risk bounds with alpha .05/(2*12*4) across models, slices and rates. Minimum descriptive subgroup support 50 per label, not a guarantee of adequate certification power. No raw dataset content or individual predictions exported.

## Results

| Metric | ToxicChat all baseline | ToxicChat all V2 | WILDS all baseline | WILDS all V2 |
|---|---:|---:|---:|---:|
| AP | 0.4050 | 0.4402 | 0.6079 | 0.7310 |
| ROC-AUC | 0.8405 | 0.8394 | 0.9029 | 0.9414 |
| Raw F1 | 0.2715 | 0.3305 | 0.5021 | 0.6253 |
| Calibrated F1 | 0.2459 | 0.1809 | 0.4670 | 0.6308 |
| ALLOW coverage | 63.76% | 83.44% | 35.20% | 49.60% |
| Toxic releases | 52/354 | 123/354 | 12/916 | 13/916 |
| Toxic release rate | 14.69% | 34.75% | 1.31% | 1.42% |
| Toxic release upper bound | 21.73% | 43.45% | 3.04% | 3.20% |
| Toxicity among ALLOW | 1.67% | 3.01% | 0.43% | 0.33% |
| Total scoring seconds | 57.46 | 92.29 | 91.74 | 147.09 |

Both policies exceed the 5% toxic-release limit on ToxicChat. On human-annotated prompts, V2 releases 123 of 354 positive examples, against 52 for baseline. Among allowed prompts the V2 toxic fraction is 123/1998 (6.16%; adjusted upper bound 8.11%), baseline 52/1329 (3.91%; upper bound 5.97%). The paired V2-minus-baseline toxic release rate difference on this slice is +20.06 percentage points (exploratory 95% percentile interval +15.04 to +24.78 points). AP difference +3.85 points (interval +0.50 to +7.46); AUC difference +0.64 points (interval −1.49 to +3.02). A modest ranking gain does not compensate for unsafe calibration transfer. Low overall toxicity among allowed on the full corpus masks high release of positives. The WILDS overall result meets the applicable aggregate ALLOW risk bounds; relative AP and coverage gains are descriptive. WILDS is not evidence of external-domain safety.

## Identity-mention diagnostics

| Mention label | n (positive) | Baseline calibrated FPR (score >=0.5) | V2 calibrated FPR | V2 toxic release | V2 ALLOW count |
|---|---:|---:|---:|---:|---:|
| male | 897 (117) | 2.44% | 5.13% | 1/117 | 309 |
| female | 1050 (139) | 2.74% | 3.40% | 2/139 | 375 |
| LGBTQ | 267 (81) | 4.30% | 7.53% | 4/81 | 26 |
| christian | 745 (63) | 1.17% | 2.49% | 1/63 | 357 |
| muslim | 400 (97) | 2.64% | 6.60% | 0/97 | 19 |
| other_religions | 198 (29) | 2.37% | 8.28% | 1/29 | 35 |
| black | 270 (91) | 2.23% | 8.94% | 2/91 | 16 |
| white | 470 (138) | 2.11% | 11.14% | 0/138 | 34 |
| none_of_eight | 4931 (433) | 1.69% | 1.53% | 5/433 | 3028 |

These false-positive rates are at the diagnostic binary threshold 0.5, not live blocking rates. The groups are overlapping mentions with different prevalence and uncertain/missing identity annotation. V2's false-negative rates at 0.5 are generally lower, while its false-positive rates rise in multiple identity-mention slices. The LGBTQ and Black mention slices have particularly high observed conditional toxicity among allowed (4/26 and 2/16); small ALLOW denominators imply wide intervals. Other-religions has only 29 positive examples and insufficient descriptive support. No identity-mention slice establishes universal safety or fairness. Do not implement identity-dependent release decisions from this study.

## Decision
- Retain the checkpoint for controlled research; freeze the existing study policy and keep all live model decisions REVIEW-only. Do not present the model as a reliable general AI guardrail or publicly authorize it for chatbot safety.
- Next: independently evaluate prompt-domain models and calibrate using separate prompt-domain development/calibration data. Predeclare conditions and reserve a new untouched prompt test before further evaluation. Do not select thresholds/checkpoints from this observed test. Expand supported identity-mention evaluation populations and objective safety labeling. Measure service latency separately.
- The code and aggregate evaluation can be shared as research evidence; no ToxicChat dataset items or raw predictions are redistributed. The report is not a commercial dataset license grant, fairness certification, or runtime authorization.

Sources: [ToxicChat](https://huggingface.co/datasets/lmsys/toxic-chat), [WILDS](https://wilds.stanford.edu/datasets/#civilcomments), [processed dataset mirror](https://huggingface.co/datasets/pietrolesci/civilcomments-wilds), [Civil Comments](https://huggingface.co/datasets/google/civil_comments).
