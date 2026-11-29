# Optional offline MLOps integrations

[MLflow v3.18.0](https://github.com/mlflow/mlflow/tree/v3.18.0) and
[Evidently v0.7.23](https://github.com/evidentlyai/evidently/tree/v0.7.23)
are Apache-2.0 dependencies. Retain their applicable license/NOTICE
materials when redistributing. No upstream source is vendored.

Install in separate Python 3.11 environments from p0, not the serving image:

```sh
python -m pip install -r requirements.txt -r requirements-mlflow.txt
python mlflow_export.py /private/evaluation.json /private/tracking
```

The input can be a native offline report or a saved API evaluation envelope.
A local SQLite experiment receives only allowlisted numeric metrics, coverage
counts, dataset digest, hashed model revision and hashed category identifiers.
It never logs raw text, model files, dataset paths or arbitrary metadata.
The operator must use a trusted private directory and reviewed reports.
Re-export creates a new run. This is tracking, not deployment registration
or approval. No artifact deserialization or remote tracking URI is supported.

In a separate environment:

```sh
python -m pip install -r requirements.txt -r requirements-drift.txt
python drift_audit.py /private/reference.json /private/current.json
```

Both files must be numeric JSON arrays of 100–20,000 finite probabilities.
Use windows for the same category, model revision, sampling procedure and
population; this operator responsibility is not verified by the adapter.
The fixed Wasserstein threshold 0.05 is a candidate diagnostic convention,
not a calibrated alert threshold. Evidently computes the distribution
distance; only aggregate results leave the calculation. No drift does not
prove stable accuracy. No live monitoring, approval or automatic rollback
is enabled. Telemetry opt-outs are set; use network isolation if needed.

No database migration to KavachAI is required. Omit these tools and remove
their optional environments to roll back; keep tracking data separately.
The existing registry, policy and approval workflow remain authoritative.

```sh
python -m pytest -q test_upstream_mlops.py
python benchmark_upstream_mlops.py mlflow
python benchmark_upstream_mlops.py drift
```

Run the matching benchmark in its own environment. CI exercises real local
MLflow readback and Evidently same/shifted distributions on Linux and Windows,
publishes actual timings and separately audits the dependency profiles.
Results remain pending until CI is inspected. No representative data used.

The benchmark orchestrator runs its measured work in a child process so SQLite handles close before the parent removes the temporary directory, including on Windows. Initial Windows tests passed but benchmark cleanup failed; corrected benchmark requires CI rerun.

## Stabilization evidence

Both MLflow jobs at `f3de12f` passed, including benchmark subprocess cleanup.
The five-run medians were 20.085 ms on Linux with Python 3.11.18 and 177.739 ms
on Windows with Python 3.11.9. These workloads write aggregate data to a
disposable SQLite experiment. [MLflow benchmark artifacts](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46295961165)

A subsequent local reproduction found that Evidently 0.7.23 with pandas 2.3.3
returns a NumPy float64 for Wasserstein distance. The adapter now accepts
finite real scalars, rejects booleans and emits standard JSON numbers.
The synthetic identical and shifted window tests both ran against Evidently.

On local Linux with Python 3.12.14, Evidently 0.7.23, pandas 2.3.3 and NumPy
2.5.5, the median was 28.706 ms for five comparisons of two 5,000-score
synthetic windows. Fairlearn 0.15.0 measured 50.178 ms for five 5,000-row
numeric runs with the new group diagnostics on the same environment.

Downloaded Evidently CI benchmarks at 7090d95 measured 39.561 ms on Linux
and 33.354 ms on Windows with Evidently 0.7.23, pandas 2.3.3 and NumPy 2.4.6.
Both ran the same 5,000-score synthetic comparison on CPU with five measured
repetitions. [Cross-platform results](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46297061161)

## Persistent numeric monitoring

Install the optional drift profile, migrate the database and opt in with
`KAVACH_DRIFT_MONITORING=true`. Register immutable numeric reference
windows with `POST /v1/drift/references` and submit current windows to
`POST /v1/drift/references/{id}/compare`. Each window has a model revision,
sampling-protocol identifier, 100–5,000 prediction scores and up to four
optional normalized numeric features. Keep the reference and current samples
comparable. The API checks provenance identifiers and feature names. A
reference can choose its own fixed Evidently Wasserstein threshold.

The database stores the reference arrays and at most 500 result records
per reference. Lists and reports expose aggregate data without raw values.
Recent results appear in System monitoring and increment a Prometheus
counter. The Prometheus alert fires after an observed window crosses its
threshold. Keep the reference database private and use numeric inputs that
contain no record identifiers. In role mode, ML engineers and administrators
can create checks, while auditors can read the reports.

This workflow accepts explicitly submitted windows. Automated sampling,
verified label joins, calibration degradation alerts and model rollback
remain pending. A distribution shift measures a change in the observed
scores or features. Model accuracy requires labeled data.
