# Native model lifecycle

Run the database migration and configure the tenant role keyfile, operator
key and audit key. Set `KAVACH_MODEL_ARTIFACT_DIRECTORY` to a trusted,
read-only directory. Store the registered primary artifact at
`<sha256>.safetensors` or `<sha256>.onnx`. The service verifies the file
at candidate submission and again before granting advisory approval.
Additional tokenizer, configuration and external ONNX data require
separate verification.

ML engineers and administrators submit an immutable model card to
`POST /v1/model-lifecycle/versions`. The card links an existing registry
digest and saved evaluation run. The run digest and model revision must
match the registry. Versions are unique by artifact and family revision.
The read endpoints return the card, registry provenance, evidence type and
current review state.

An administrator other than the submitter can use
`POST /v1/model-lifecycle/versions/{digest}/review` to approve a candidate
for advisory work, reject it, or revoke an advisory approval. The approval
requires complete validation and test coverage and expires after the
chosen period. Registry retirement takes precedence in the projected
lifecycle state. All transitions preserve an HMAC-verified event with
actor, tenant and reason. Keep the same audit key to verify history.

Use `POST /v1/model-lifecycle/versions/{digest}/comparisons` with a
`baseline` digest to compare same-family versions. The adapter reuses
native held-out and language comparison, which requires a matching
dataset and evaluation protocol. The record also reports observed whole-run
elapsed time and the configured metric and elapsed-time budgets. Compare
runs on equivalent hardware and settings before interpreting elapsed time.
The comparison is persisted in the candidate's signed event history.

The public evaluation API accepts synthetic input. This lifecycle grants
advisory approval only. Classification, artifact loading and production
promotion remain independent of these records.
