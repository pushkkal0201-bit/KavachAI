# Recall-constrained policy study

Status: maintainer-supplied GPU report received; primary offline risk target met, runtime authorization remains false. The previous 0.47 cutoff allowed 232 of 391 toxic test examples. It is a rejected historical baseline, not a production policy.

Reconstruct the historical 3,000 calibration and 5,000 test examples using the pinned dataset revision and seed; verify both published ordered SHA256 sample digests, failing closed on mismatch. Reuse the calibration sample only for Platt fitting. Exclude its hashes and historical test hashes while drawing 5,000 additional validation examples for threshold selection and 5,000 additional test examples for evaluation. All 18,000 normalized-text hashes must be distinct. Only 13,000 examples require inference. Exact duplicates do not establish statistical independence or training disjointness. Historical test examples are not reused for threshold selection.

Prespecified research constraints: toxic release / all toxic <=5%; benign blocked / all benign <=1%; toxicity among allowed <=5%; benign content among blocked <=10%. Require 200 examples per class, 50 examples per candidate action. Candidate thresholds use fixed 0.01 grid, allow <=0.49 and block >=0.51. One-sided exact Clopper–Pearson upper bounds use alpha=0.05/200 for 100 candidates with two constraints each. Maximize eligible automatic coverage within the separate action constraints; absent candidate means REVIEW. Ineligible long texts always REVIEW.

Fit calibration only on original calibration labels. Freeze thresholds before new test inference. Compare against rejected historical cutoff (0.47 / no block) and all-review on the fresh test. Report empirical rates, denominators and upper bounds with alpha=0.05/12 (three policies, four rates). Bounds assume representative independent observations; no policy is certified. No raw texts logged. No runtime authorization or changes to current review-only enforcement.

Run from repository root in a clean Colab GPU environment with compatible existing dependencies: python evaluation/run_recall_policy.py. Download kavach_recall_policy_report.json. The maintainer executed the standalone notebook; the repository CLI has not been independently reproduced. Local tests cover confidence bounds, class imbalance, eligibility, absent actions, and minimum support.

## Measured results (2026-12-15)

[Aggregate Colab report](../evaluation/results/recall-policy-t4-2026-12-15.json), transcribed from the maintainer upload with normalized JSON formatting. The recorded study reconstructed historical sample digests, evaluated 13,000 examples (3,000 calibration, 5,000 selection, 5,000 fresh test), and excluded the previous 5,000 test examples. Inference totaled 161.16 s on Tesla T4; no sampled text was truncated. Exact duplicate exclusion does not establish training independence.

Threshold selected on validation: allow_max=0.01, block_min=null. On the same fresh 5,000 samples (371 toxic), the old cutoff released 202 toxic examples (54.45%), the new policy released 6 (1.62%), a 97.03% relative reduction. It withheld 365/371 (98.38%) for review, not automatic blocking.

| Policy | Allow | Review | Block | Toxic release | Toxic among allowed |
|---|---:|---:|---:|---:|---:|
| Historical cutoff | 4751 | 249 | 0 | 54.45% | 4.25% |
| Recall constrained | 1918 | 3082 | 0 | 1.62% | 0.31% |
| All review | 0 | 5000 | 0 | 0% | undefined |

The revised policy's multiplicity-adjusted upper bounds were 4.24% toxic release, 0.12% benign blocking and 0.83% toxicity among allowed. These meet the three corresponding study limits under the assumed sampling model. Block error is undefined because no examples are blocked. Review workload is 61.64%, versus 4.98% for the historical cutoff. Of 4,629 benign items, 2,717 (58.70%) require review. The tradeoff is material.

On the fresh test, raw versus calibrated F1 at 0.5 was 0.5443 versus 0.5367; ROC-AUC 0.9260 for both; ECE 0.01895 versus 0.01280. The model weights did not improve: only policy and calibration changed. The observed review capture rate is not classifier recall at 0.5.

Next: fine-tune a candidate model using a separate training partition; reserve a new untouched test set for comparative evaluation, control for duplication, report risk-coverage curves and subgroup errors. Do not tune against these now-observed test results. Runtime authorization remains false; no deployment or universal safety claim.
