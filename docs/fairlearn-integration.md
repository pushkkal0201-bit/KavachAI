# Optional Fairlearn evaluation

Upstream: [Fairlearn v0.15.0](https://github.com/fairlearn/fairlearn/tree/v0.15.0)
(MIT; imported via its public MetricFrame API, no vendored source).
Retain the distribution's copyright and license notices when distributing
a profile with Fairlearn. See the upstream integration plan for licensing
and admission constraints.

## Install and migrate

Use a separate local Python 3.11+ environment with the existing base/model
dependencies and CPU runtime. From p0:

```sh
python -m pip install -r requirements-fairness.txt
python evaluation.py /private/dataset.json /private/model model-revision --fairlearn
```

The flag is offline-only. Default CLI, HTTP requests, queue, policy and
production serving remain unchanged and do not import Fairlearn. No database
migration is required: the optional report adds a new top-level field without
replacing any existing fields or schema. Roll back by omitting the flag
or removing the optional environment. Do not overwrite original reports.

The adapter computes candidate positive prediction rates, false positive and
false negative rates by supplied language annotation on held-out rows, at
the same validation-only thresholds as native evaluation. It does not infer
demographic attributes. It suppresses groups below 20 samples, returns null
for undefined rates, and does not report a gap when any group is suppressed
or undefined. If any held-out row lacks a language or category score, the
category audit is inconclusive. This is a descriptive language-quality
diagnostic, not demographic fairness certification, statistical significance
or permission to automate enforcement. Group support alone is not adequate
representative validation. No raw text or per-row scores are exported.

## Verification

```sh
python -m pytest -q test_fairness_audit.py test_evaluation_comparison.py
python benchmark_fairness.py
```

The benchmark runs a deterministic 5,000-row numeric workload on CPU after
one warmup and records five actual timings, median and environment. It is
a metrics-computation benchmark, not moderation throughput or accuracy.
The dedicated Linux/Windows workflow imports the real library, runs tests and
uploads benchmark JSON. The separate dependency audit includes the fairness
profile. No benchmark numbers are claimed until artifacts are reviewed.

## Observed verification at 6301d69

- [Foundation CI for the regression fix](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294772339): eight of eight jobs passed.
- [Optional evaluation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889760): both Linux and Windows passed; each ran eight tests using the real Fairlearn package.
- [Dependency security CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889611): all nine profiles passed, including fairness. This is not container security clearance.
- [Linux benchmark](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889760/artifacts/15323348465): 5,000 synthetic numeric rows, five repetitions, median 0.065298717 seconds, Python 3.11.18, Fairlearn 0.15.0.
- [Windows benchmark](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889760/artifacts/15323143267): same synthetic workload, median 0.0791079 seconds, Python 3.11.9, Fairlearn 0.15.0.
- [Foundation CI for the adapter](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889652): seven jobs had passed at inspection; the base Windows job was still running. Do not claim final success without rechecking.

These downloaded benchmark artifacts measure aggregate metric calculation only, not inference throughput, fairness, real-world accuracy or release readiness. No external datasets were used.

## Language-group error analysis

Each reported group now includes its confusion counts and descriptive 95%
Wilson intervals for selection, false-positive and false-negative rates.
The support floor applies to each interval's denominator. For example, a
large group with too few negative examples still has no false-positive
interval. The estimates assume independent observations and do not provide
a significance test for differences between groups.

To create an accessible offline HTML visualization alongside the JSON, add
`--fairlearn-html /private/new-report.html` to the evaluator command. Use a
new destination. The HTML shows held-out language group rates, support and
intervals using native meters and tables.
