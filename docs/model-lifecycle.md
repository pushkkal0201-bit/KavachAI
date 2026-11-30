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

## Shadow inference

Shadow mode supports one advisory-approved CPU ONNX candidate. Configure
`KAVACH_SHADOW_CANDIDATE_SHA256`, `KAVACH_SHADOW_TOKENIZER_DIRECTORY`,
`KAVACH_SHADOW_SAMPLING_KEY` (at least 32 bytes), and
`KAVACH_MODEL_ARTIFACT_DIRECTORY`. The active primary must have a distinct
`KAVACH_MODEL_SHA256`. The candidate graph is verified at startup. Use
trusted, read-only graph and tokenizer files.

Text moderation and batch requests can be sampled after the primary returns
scores. Sampling is deterministic for a given input and sampling key.
Configure `KAVACH_SHADOW_SAMPLE_PERCENT` (default 1),
`KAVACH_SHADOW_TIMEOUT` (default 2 seconds), and
`KAVACH_SHADOW_DISAGREEMENT_GAP` (default 0.25). A dedicated executor handles
one candidate task per API process. Busy samples are dropped. A timeout
leaves the primary response available and keeps the candidate slot occupied
until the native call exits. The candidate shares process memory with the
primary, and candidate scores never enter the primary decision.

The worker checks candidate approval before each sample. It stores hourly
aggregate counts and elapsed time, with a seven-day report window. Writes
prune expired aggregates. Neither submitted text nor individual predictions
are persisted by shadow evaluation. Named ML engineers, administrators and
auditors can read aggregate history at `GET /v1/model-lifecycle/shadow` with
the operator key or through the Model registry dashboard.

`GET /v1/model-lifecycle/versions/page` accepts optional `family`, effective `status`, `cursor` (last digest) and bounded `limit` (1–100). Results use digest order; expiry and retirement are reflected in status filtering. The existing operator-key and named role checks remain in force, and the original array endpoint is unchanged.
