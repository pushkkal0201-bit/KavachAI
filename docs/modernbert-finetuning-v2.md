# ModernBERT V2 — controlled fine-tuning experiment

Status: maintainer-supplied Colab run completed, aggregate metrics and binomial bounds checked. Candidate retained for further research review; **not authorized for runtime enforcement or production use**. The notebook is provided for reproduction, not model weights. Independent GPU replication and independent Drive checkpoint verification have not been performed.

## Reproduction and protocol

- [Executable Colab notebook](../evaluation/notebooks/KavachAI_ModernBERT_V2.ipynb), [aggregate result](../evaluation/results/modernbert-v2-t4-2026-12-16.json).
- Fresh Colab T4, pinned Civil Comments dataset revision `f2970eb3a55777454c94069077cc8d9b5866312d`, seed 42, binary label toxicity >= 0.5. Pin ModernBERT-base revision `8949b909ec900327062f0ebf497f51aef5e6f0c8` and Toxic-BERT revision `4d6c22e74ba2fdd26bc4f7238f50766b045a0d94`.
- Reconstruct and verify all five previously used sample digests (23,000 examples), exclude normalized exact-text hashes from new samples. Reserve 3,000 development, 3,000 calibration, 5,000 policy-selection, and 8,000 test examples. Train on 30,000 distinct training examples excluding all reserved hashes, with 7,500 positive labels (enriched prevalence). Exact hash deduplication does not exclude near duplicates or pretrained-model overlap.
- Train a newly initialized binary sigmoid head and full base encoder (not a new LLM trained from scratch); 3 epochs, 256-token training length, FP16 mixed precision, effective batch size 32, AdamW 2e-5, warmup/decay, clipping. Choose checkpoint by highest development average precision, earlier epoch breaks ties. Save improved checkpoints before evaluating the final holdout.
- Each model independently fits a Platt calibrator on the new calibration samples, chooses thresholds on the separate policy-selection set, and freezes the policy before final test inference. Score at 512 tokens; abstain on longer inputs. Identical final test examples for both. Use the same fixed-grid recall-constrained policy with four prespecified risk limits, multiplicity-corrected one-sided exact binomial bounds.
- This run uses public data and does not automatically publish weights. Report contains no raw examples or credentials.

## Results (2026-12-16)

Training: 2,810 optimizer updates and four skipped updates, 1,705.95 seconds including development scoring and checkpoint I/O. Best checkpoint epoch 2 (development AP 0.752599, compared with 0.713357 at epoch 1 and 0.749329 at epoch 3). The report states the selected checkpoint was saved to Drive and its saved weights hash checked in the notebook. No checkpoint bytes were supplied to the repository.

| Metric | Toxic-BERT | ModernBERT V2 |
|---|---:|---:|
| Raw precision | 0.646635 | 0.514000 |
| Raw recall | 0.411945 | 0.787136 |
| Raw F1 | 0.503274 | 0.621900 |
| ROC-AUC | 0.920807 | 0.953161 |
| Average precision | 0.574365 | 0.734408 |
| Calibrated F1 | 0.472332 | 0.622144 |
| Calibrated Brier | 0.049290 | 0.038765 |
| Calibrated ECE (15 bins) | 0.008401 | 0.008719 |
| Test inference seconds | 89.21 | 133.01 |
| Automatic coverage | 45.125% | 61.300% |
| Allow count | 3610 | 4904 |
| Review count | 4390 | 3096 |
| Toxic release | 8/653 (1.225%) | 14/653 (2.144%) |
| Toxic release upper bound | 2.766% | 4.004% |
| Toxicity among allowed | 8/3610 (0.222%) | 14/4904 (0.285%) |
| Toxicity among allowed upper bound | 0.504% | 0.538% |
| Block count | 0 | 0 |

Both chose allow_max=0.01 and no supported block threshold. Both pass the applicable prespecified test bounds and minimum active action counts; conditional block error remains undefined. V2 covers 1,294 additional examples automatically (+16.175 percentage points), but releases six more toxic examples and produces lower raw precision, slightly higher calibrated ECE, and slower batch inference than baseline. Test throughput was approximately 60.15 versus 89.67 examples/s; this is not a per-request API latency benchmark.

## Decision and limitations

Retain V2 as the preferred **research candidate** under the predeclared AP/coverage/active-bound gate; keep Toxic-BERT as the baseline and do not promote either policy to runtime authorization. The aggregate report supports descriptive comparisons, not a statistical superiority claim: paired predictions and multiple-seed runs are unavailable. Additional work: evaluate fresh independent domain and identity-subgroup slices, latency under representative serving workloads, explicit review fallback and fail-closed behavior, and independent checkpoint verification before publication. This 8,000-example holdout is now observed; never use it to select future hyperparameters or thresholds. Binary, English-oriented annotator-labeled toxicity is not general LLM safety or multimodal moderation. Confidence bounds rely on independent representative observations and do not establish production safety.

Upstream assets: [ModernBERT-base](https://huggingface.co/answerdotai/ModernBERT-base), [Civil Comments](https://huggingface.co/datasets/google/civil_comments), [Toxic-BERT](https://huggingface.co/unitary/toxic-bert). Preserve upstream attribution and applicable licenses if releasing weights.

Follow-up: [frozen V2 transfer and identity-mention audit](modernbert-v2-transfer-audit.md) demonstrates failure of the existing policy on chatbot prompts. Runtime authorization remains disabled.
