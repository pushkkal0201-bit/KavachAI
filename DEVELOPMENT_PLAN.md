# KavachAI development plan

## Repository audit

Reviewed main at ae46a5b, PR #1 at 703b7b4 and PR #2 at 02618a6.
PR #1 adds API key and request-size controls, telemetry, dashboard provisioning
and Kubernetes. PR #2 adds local Transformers, model-specific thresholds and
REVIEW fallback. Their API, Dockerfile and service documentation overlapped.
The root and service dependency manifests diverged. The original service had
a process-global classifier, no persistence or migrations, and validation
errors could include submitted inputs. Existing tests used synthetic inputs.
No real-model evaluation evidence or approved model artifacts were present.

## Independent milestones

Implementation, integration verification, model validation and release approval
are tracked independently. Use Pending, In development, Implemented, Integration
verified, Model validated, Blocked and Release approved as applicable. A dash
indicates a milestone that does not apply. Optional integrations, accelerator
availability and access to representative data do not gate independent
implementation. Synthetic fixtures establish engineering behavior only.
Production approval requires the relevant operational evidence and model
validation for the actual deployment.

| Phase | Implementation | Integration | Model | Release | Verification target |
| --- | --- | --- | --- | --- | --- |
| P0 Foundation | Implemented | Integration verified | — | Pending | Compatibility, health probes, migration and deployment checks |
| P1 Text | In development | Integration verified | Blocked | Pending | Bounded local inference, policy tests and real-model evaluation evidence |
| P2 Guardrails | In development | Integration verified | Pending | Pending | Defensive fixture tests and provider contracts |
| P3 Images | In development | Integration verified | Pending | Pending | Validated image pipeline and licensed evaluation |
| P4 Audio/video | In development | Integration verified | Pending | Pending | Bounded processing and timeline fixtures |
| P5 Privacy | In development | Integration verified | Pending | Pending | Synthetic entity, redaction and retention tests |
| P6 Policies | In development | Integration verified | Pending | Pending | Versioning, rollback and deterministic replay |
| P7 Risk | In development | Integration verified | Pending | Pending | Signal aggregation and decision provenance tests |
| P8 Evaluation | In development | Integration verified | Pending | Pending | Reproducible datasets, metrics and reports |
| P9 MLOps | In development | Integration verified | Pending | Pending | Integrity, approval and lifecycle evidence |
| P10 Inference | In development | Integration verified | Pending | Pending | Queue, worker and controlled saturation tests |
| P11 Reliability | In development | Integration verified | Pending | Pending | Live dashboards, alerts and recovery |
| P12 Dashboard | In development | Integration verified | — | Pending | Backend-connected pages and browser tests |
| P13 Governance | In development | Integration verified | Pending | Pending | Tenant, identity and signed audit verification |
| P14 Integrations | In development | Integration verified | — | Pending | SDK contracts, delivery and demo |
| P15 Release | In development | Integration verified | — | Pending | Release criteria and deployment evidence |

## Evidence and blockers

- P0 Redis results expire and are keyed by an HMAC covering the artifact
  version, policy and text. Redis is optional. The database queue supports
  bounded admission, leases, cancellation and retries. SQLite API and recovery
  tests, concurrent admission tests and live Redis expiration and recovery tests
  passed locally. The current change has no live Kubernetes rollout evidence.
- P1 retains ordered batches, model token limits, inference deadlines and bounded
  in-flight work. The pinned English `unitary/toxic-bert` checkpoint was
  rechecked against the recorded SHA-256 and rerun on CPU. It returned all six
  expected scores and routed to REVIEW. This was a smoke test for runtime and
  response shape. Locally configured models remain REVIEW under candidate
  policy files until enforcement approval is available.
- P1 and P8 now have a CPU context endpoint, persistent human review, optional
  language and ONNX adapters, and versioned offline evaluation. Tests exercised
  the actual local language detector and ONNX runtime with benign fixtures and
  verified held-out calculation without using the test split to set thresholds.
  The pinned English checkpoint passed CPU Transformers/ONNX score parity on
  five benign fixtures. The largest absolute difference across all six labels
  was 1.28e-9 against a 1e-5 tolerance. Representative calibration remains open.
  [Measured parity report](docs/evidence/toxic-bert-cpu-parity.json)
- P1 verifies an optional primary weights or ONNX graph digest before loading
  and scopes Redis entries by that digest. Both real CPU adapters passed the
  API smoke test with digest pinning. The context API can score each prior
  message on its own detected route, and a real English checkpoint returned all
  six labels for both the target and a prior message. Joint conversation
  inference and representative multilingual validation remain open.
- P2 provides a stage-aware local guardrail provider and a verified HTTP endpoint.
  Heuristic signals and provider failure route to REVIEW. Validation and
  broader guardrail coverage are pending. Structured output can be checked
  against an operator-configured local Draft 2020-12 schema. Synthetic API
  tests cover valid documents, invalid JSON, schema mismatch, local references
  and disabled external retrieval. Enterprise guardrail events add schema
  checks, composed topic and tool policies, output privacy findings, citation
  reference and quote checks, inert document scanning and single-use operator
  approval bound to the request and policy. Optional Hugging Face mapping,
  loopback Ollama, LangChain and LangGraph adapters leave enforcement advisory.
  LangChain and LangGraph ran locally. The combined 74-case suite passed.
  A live Ollama integration and representative guardrail validation remain open.
  [Guardrail event contract](docs/enterprise-guardrails.md)
- P3 through P5 provide bounded local image, PCM WAV and video structure checks
  and email/phone redaction. Synthetic tests verify parsing and redaction. P3 also has a
  separate CPU Transformers classification route with optional digest pinning
  and explicit coverage. The pinned Falconsai model returned both configured
  labels through the API on a synthetic landscape. Image analysis now includes
  ordered batches, Tesseract OCR, EXIF/ICC presence, perceptual duplicate
  candidates and persistent reviews. A two-image synthetic batch using actual
  Tesseract 5.5.0, FalconSai and Toxic-BERT completed in 1.106 seconds on Linux
  CPU, recognized 27 characters, found the synthetic email and confirmed the
  duplicate fingerprint. The 64-case combined suite passed. Representative
  image and OCR validation and release approval remain pending.
- P4 audio jobs now verify a pinned CTranslate2 checkpoint, transcribe bounded
  PCM in a cancellable CPU process and moderate timestamped segments through the
  text pipeline. The actual Whisper Tiny checkpoint completed the 4.28-second
  synthetic SQLite API job in 2.757 seconds (322,464 KiB peak speech-process
  RSS). Text coverage in that run was heuristic. Real ASR integration is
  verified on Linux CPU. Representative model validation and release approval
  remain pending. [Setup and CPU evidence](docs/audio-moderation.md)
- P4 video jobs now use bounded FFmpeg probing, sampling and extraction,
  optional image and speech inference, and advisory subtitle and speech
  moderation with timestamps and coverage. The five-second synthetic MP4
  completed in 4.414 seconds with real FalconSai and Whisper Tiny inference
  plus heuristic subtitle and transcript checks. Representative video model
  validation and release approval remain pending. [Video evidence](docs/video-moderation.md)
- P5 now provides configurable entity inspection, offsets, masking,
  pseudonymization, and expiring count-only reports with explicit deletion.
  Local spaCy and Presidio adapters passed on a generated synthetic entity-ruler
  pipeline. Representative NER and privacy detection validation and release
  approval remain pending. [Privacy contract and evidence](docs/privacy-intelligence.md)
- P6 and P7 persist immutable review-priority versions, support activation and
  rollback, and reproduce advisory assessments with per-signal contributions.
- P10 and P11 have bounded executor and queue behavior, controlled saturation
  and recovery coverage, and finite-label cache, queue and executor metrics.
  Live database counts now feed Prometheus and the monitoring view.
  Grafana provisions p50, p95 and p99 views with queue, review backlog and
  pipeline availability. Promtool validated three alert rules. Long-duration
  load testing, Grafana rendering and alert delivery remain pending.
- P8 synthetic API evaluations use the versioned local model and persist
  timing, dataset provenance and held-out diagnostics. The offline evaluator
  also reports F1, AUROC, average precision, Brier score and calibration bins.
  JSON, CSV, Markdown and HTML exports passed. Pinned Toxic-BERT scored four
  benign synthetic rows in 0.194 seconds on Linux CPU. Representative and
  subgroup evaluation remain pending.
- P9 and P13 persist model provenance, expose registration and retirement with
  operator-scoped access, and verify signed lifecycle events. A tampered
  signature is rejected. Identity federation, tenants and release promotion
  remain pending. Optional Ed25519 decision signatures now verify persisted
  passports and retain public keys across private-key rotation. Tests verified
  old and new records and rejected modified content. External audit anchoring
  remains pending. The separate-database tenant profile supports all six roles,
  credential expiry, policy approval separation and actor provenance.
  Synthetic tests verified cross-tenant key and database isolation. Shared
  process tenancy, federation and identity lifecycle remain pending.
  [Authorization profile](docs/tenant-authorization.md)
- P12 serves an operations dashboard connected to readiness, reviews and
  job status. Local headless Chromium passed the API-key error and recovery,
  persisted review approval and completed-job lookup flows against a migrated
  SQLite service. The `dashboard-browser` Actions job runs the same browser
  test over loopback and uploads a screenshot after the assertions pass.
  The dashboard now includes connected text, image, audio, video, guardrail,
  privacy, decision and provenance, policy, model, evaluation and monitoring
  views. Both existing desktop and added mobile Playwright flows passed on
  migrated SQLite. The mobile flow covers text and image, privacy report
  deletion, guardrail checks, decision replay, policy simulation, theme and
  real counter readings. Media upload and operator model workflows need
  additional browser scenarios.
- P14 and P15 provide a buildable Python wheel, an HTTP client and a synthetic
  release smoke command. The command passed against the read-only CPU
  container with migrated SQLite and a running worker. An external release
  and enterprise integration verification remain pending. The TypeScript SDK
  built with declarations and passed five tests, including a live migrated
  API covering moderation, durable jobs and replay. The npm package contents
  were inspected with a dry-run pack. Decision idempotency and durable,
  signed webhook retries passed a live loopback receiver test, including
  concurrent submission, 503 recovery and stable event identity. Registry
  publication and external receiver verification remain pending.
  [Decision delivery contract](docs/decision-delivery.md)
- P1 model validation is blocked by unavailable representative, labeled target
  domain data. Validating release behavior requires approved validation and
  held-out datasets, model-specific thresholds, and measured results on the exact
  artifacts. Unvalidated configurations remain advisory.
- The [master specification](docs/MASTER_SPECIFICATION.md) is preserved in the
  repository. The [49391ae implementation audit](docs/implementation-audit.md)
  lists the existing behavior and open requirements for all 16 phases.

### Deployment verification

- The Python 3.11 image built, migrated SQLite on a writable temporary mount
  with a read-only root, served the dashboard and passed the SDK smoke test.
- PostgreSQL 17 upgraded and downgraded the schema on a disposable instance.
  Live PostgreSQL and Redis readiness, persisted reviews and successful
  processing of a queued job were verified. Redis expiration, authenticated entries, fallback,
  recovery and API cache hits passed against Redis 7.4.
- The local service and SDK suites passed 47 tests on Python 3.12, including
  the real optional ONNX and language dependencies. Ruff, mypy and dashboard
  JavaScript syntax checks passed. The CI workflow covers Linux and Windows.
  Grafana browser verification and a live Kubernetes rollout remain open.
- The latest local regression run passed 53 tests on Python 3.12, including
  live Redis 7.4, headless Chromium, the SDK and optional language and ONNX
  runtime tests. PostgreSQL 17 Alpine passed upgrade, downgrade and re-upgrade
  on a disposable instance. Live readiness, review persistence and completed
  job persistence passed across application restarts.
- The audio, video and passport increments passed 62 combined pytest cases
  across the service, SDK, optional runtimes, live Redis 7.4 and headless
  Chromium, plus Ruff and mypy. PostgreSQL 17 passed the job-kind migration
  upgrade, downgrade and re-upgrade on a disposable database. The evaluation
  and dashboard increment passed 77 combined pytest cases, Ruff, mypy and
  JavaScript syntax checks. PostgreSQL 17 also passed upgrade to 0011,
  downgrade to 0006 and re-upgrade. The signing, SDK and delivery increments
  passed 79 combined Python cases, Ruff, mypy and TypeScript checks. The
  signed decision and SDK commit passed all seven Actions jobs.


### Release and cluster readiness

- The baseline dependency scan reported advisories in Starlette, Pillow and
  pytest. The updated base requirements returned zero known vulnerabilities
  in the repeat PyPI audit. Optional runtime dependencies require separate
  scanning. The container workflow produces Trivy JSON and CycloneDX SBOM
  artifacts from the built image for release review. The first Trivy scan
  reported 56 high-severity findings, 54 in Debian packages and two in
  vendored Python packaging libraries. It identified fixes for three of them.
  The image now applies available Debian and setuptools upgrades at build
  time. Remaining scanner findings require release review.
  [Container security evidence](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46291672135)
- Linux CPU, headless Chromium, Redis and optional integration tests passed
  83 combined cases, including all six roles and policy approval. PostgreSQL 17 restored a synthetic passport into a fresh
  database from a custom-format backup.
- Kustomize rendered the PostgreSQL API and worker profile, and the optional
  KEDA trigger uses a read-only backlog query. The local environment has no
  Kubernetes context. Rollout, scaling and production release approval remain
  pending. [Deployment profile](deploy/postgres/README.md)

### Security continuation at 315fc29

- Downloaded the latest image scan and SBOM from run 46292180209. The scan reported 53 HIGH and no CRITICAL findings, all HIGH entries in Debian with no listed fix; six pip advisories had listed fixes. See [security evidence](docs/security-release.md).
- Added candidate pip remediation, fresh base-image build, automated scan/SBOM consistency checks and separate dependency-audit matrix. Fresh CI and security scan results must be recorded before release. Production approval remains pending.

- Rescan at 2b4d39a passed all seven foundation jobs; the six previous pip findings disappeared. The new report contains 54 HIGH findings (53 Debian, one setuptools), no CRITICAL findings, and three entries with listed fixes. Optional profile audits passed for five of eight profiles; Transformers/ONNX and signing reported findings. See [observed rescan](docs/security-release.md#observed-rescan-at-2b4d39a).
- Candidate optional dependency floors are updated to the audit's reported fix versions, with a new offline CPU text/image adapter smoke job. Fresh dependency audits, runtime regressions and pinned-checkpoint verification remain required. Release approval remains blocked.

### Evaluation and runtime evidence continuation

- At 283d278, all eight engineering jobs and eight dependency audits passed. The downloaded image report retained 54 HIGH and 56 release-blocking entries; production remains blocked. Added final runtime packaging inventory collection to investigate setuptools attribution.
- P8: Added metadata-only immutable local dataset registration, language-annotated held-out diagnostics, and a comparison API that rejects mismatched datasets/protocols and reports missing metrics and regressions. Operator provenance declarations are not independent license verification. Representative data and validation are still outstanding. New regression tests and CI verification pending.

- Added dedicated pinned pretrained CPU verification workflow. It downloads only named files from recorded model revisions, verifies recorded weight hashes and the speech manifest, then executes text/ONNX parity, image scoring and synthetic audio smoke. Reports retain actual versions and timing, not raw transcripts. Workflow execution is pending; historical evidence is not reused as new-runtime verification.

- Initial evaluation increment CI caught a mypy assignment mismatch for language thresholds; corrected the type flow, added API comparison coverage and language-stratified regression comparisons. Awaiting rerun.

### Upstream integration audit

- Reviewed all 15 proposed upstream repositories, source documentation and selected manifests. See [upstream plan](docs/UPSTREAM_INTEGRATION_PLAN.md). No root license found in KavachAI's audited tree; owner licensing decision remains pending. Faster-whisper and KEDA are existing integrations, not new work.
- Fixed the comparison helper scope error identified by CI at eda640b and added an incomplete-global-coverage regression test. Fresh CI verification required.

- Added optional Fairlearn 0.15.0 language-group metrics to offline evaluation, with validation-only thresholds, suppression for small groups, explicit undefined rates, no raw text export, separate dependency profile, cross-platform integration tests and numeric CPU benchmark workflow. No serving change or DB migration. Actual CI and benchmark results pending.

- Regression-fix CI at 51ab19d passed eight jobs. At 6301d69, Fairlearn integration CI passed Linux and Windows (eight tests each), all nine dependency audits passed, and downloaded benchmarks measured 65.30 ms Linux and 79.11 ms Windows median on the 5,000-row numeric fixture. Seven foundation jobs passed at inspection; base Windows still running. See [evidence](docs/fairlearn-integration.md#observed-verification-at-6301d69).
- Downloaded prior pinned checkpoint evidence from [run 46293931509](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293931509/artifacts/15323341068): all three checks passed with Python 3.11.18, torch 2.15.0+cpu, Transformers 5.24.1, ONNX 1.23.2, ONNX Runtime 1.32.0, faster-whisper 1.2.1 and CTranslate2 4.9.1. Maximum text/ONNX difference 1.280568540096283e-9; synthetic image inference 0.238970378 s and speech job 1.783 s. These are runtime smoke observations, not representative validation.

- Final Fairlearn foundation CI at 6301d69 passed all eight jobs (run 46294889652). Added optional MLflow local SQLite aggregate tracking and Evidently offline numeric prediction drift, separate pinned profiles, unit and real-library tests, benchmarks and cross-platform CI. No serving or schema changes. Fresh verification pending; advanced deployment lifecycle and live monitoring remain open.

- At 3cff8ad all 11 dependency profiles passed; MLflow Linux integration passed. Evidently Linux failed on pandas 3.1.1 removing infer_dtype_from_object. Added pandas <3 compatibility constraint and explicit profile import checks; rerun pending. Added optional IndicLID first-stage adapter with local digest-checked fastText artifacts, conservative script routing and abstention, preserved Lingua default, synthetic native runtime test and separate audit. Upstream weights, Windows native build and representative validation remain pending; no weights downloaded.

- At 3cff8ad all eight foundation jobs passed. MLflow Windows unit/integration tests passed (3 passed, 1 unrelated profile skipped), but its benchmark failed because a cached SQLite handle prevented temporary-directory deletion. Run benchmarks in a subprocess and clean up after process exit; new verification pending.

### Takeover stabilization

- Verified remote continuity from f3de12f. The older local checkout and its
  pending changes were preserved separately. Foundation passed on the
  baseline; Windows and Linux MLflow tests and benchmark cleanup passed.
  Both Evidently jobs rejected NumPy real scalar results, and the IndicLID
  Linux fixture had unstable fastText training. Fixed both runtime paths and
  added a Windows native-runtime check. Twelve focused tests passed locally
  using real Fairlearn, MLflow, Evidently and fastText packages.
- Fairlearn now reports language-group confusion counts and descriptive 95%
  Wilson intervals with denominator-level support checks. Representative
  language validation and production approval remain pending.
- Reviewed the Figma Foundations & Components reference. Its semantic tokens
  match the existing dashboard CSS, so the next frontend increments can
  extend the live dashboard without replacing its styling stack.
- Rechecked the downloaded baseline security reports and all twelve dependency
  audits. No scanner findings were suppressed. Exact benchmark and release
  evidence is recorded in the upstream MLOps and security guides.
- The repaired local environment passed 103 combined tests, with the two
  optional PyTorch smoke cases skipped. Ruff and mypy passed. PyTorch
  serving smoke remains covered by the independent foundation CI job.
- At 7090d95 the foundation, Fairlearn and both MLflow/Evidently platform
  jobs passed. IndicLID passed on Linux. Windows source compilation reported
  that MSVC could not resolve std::string_view. The native Windows job now
  explicitly selects C++17 and UTF-8.
- The dashboard benchmark comparison uses persisted evaluation reports with
  matching protocols and datasets, rendered in the existing Figma-backed
  semantic color system. Verified on mobile Chromium with actual API reads,
  missing-metric states and selectable metric bars. Desktop and mobile media
  uploads ran against FFmpeg and the optional pinned Whisper checkpoint.
  Offline Fairlearn reports now have an HTML visualization. Signed passports
  preserve the original signed field set when retrieved after schema extensions.
- U6 now has an offline Cleanlab diagnostic for declared out-of-fold
  probabilities, exact duplicate references, numerical outliers and
  versioned human correction proposals. Synthetic real-library tests passed
  locally. The tool excludes held-out rows and leaves original labels intact.
  [Dataset quality workflow](docs/dataset-quality.md)
- Downloaded the Linux and Windows Evidently benchmarks at 7090d95 and
  recorded exact runtime versions and medians. Windows IndicLID compilation
  progressed from the missing C++17 flag to an upstream POSIX type name.
  Added an isolated MSVC compatibility header. Fresh CI is required.
- The combined local run passed 109 cases with two optional PyTorch skips.
  It included real Cleanlab, browser media uploads, signing, Redis and the
  optional evaluation profiles. Ruff, mypy and JavaScript syntax passed.
- At 70cba61, both native fastText jobs and both Cleanlab jobs passed.
  All 13 dependency profiles passed the resolver audit. IndicLID release
  weights still need independent artifact and licensing evidence.
- U3 now persists bounded versioned references and drift checks for
  prediction scores and numeric features. Actual Evidently tests verified
  threshold crossing, provenance rejection and restart persistence.
  Promtool validated the distribution-shift alert. Automated sampling
  and calibration/performance checks on verified labels remain pending.
- Drift migration 0014 upgraded, downgraded and re-upgraded on disposable
  PostgreSQL 17. The local regression passed 111 tests with two optional
  PyTorch skips. Static analysis and JavaScript syntax checks passed.
- U7 includes an optional offline OPA comparison for a digest-pinned Rego
  review-priority policy. Verified OPA 1.10.1 locally with native parity,
  mismatch reporting and restricted builtins. Native policy authority
  remains independent of OPA. [Rego parity workflow](docs/opa-parity.md)
- OPA increment local verification passed 113 combined tests with two optional
  PyTorch skips. Ruff and mypy passed. Foundation CI at 497d99f passed all
  eight jobs and published desktop and mobile screenshot evidence.
  [Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46298117443)

### Native model lifecycle continuation

- Synced to the verified development head 744a598 in the clean takeover
  worktree. The earlier worktree and uncommitted edits remain available.
- Rechecked the Foundation scan and matched the setuptools findings to
  the Python package-install layer. The package path is still missing and
  release remains blocked. Security summaries retain layer attributes.
- Added immutable model family versions, model cards, digest-bound saved
  evaluation linkage and independent named approval, rejection and
  revocation. Approvals expire and remain advisory. Same-family
  comparisons retain held-out and language-specific changes and observed
  elapsed time in the signed history. Representativeness and actual
  production promotion remain separate. [Lifecycle guide](docs/model-lifecycle.md)
- Lifecycle migration 0015 passed upgrade, downgrade and re-upgrade on
  disposable PostgreSQL 17 and the SQLite integration database. The full
  local suite passed 115 tests with two optional PyTorch skips. Ruff and
  mypy passed. The test evidence uses synthetic artifacts and classifier
  scores, with real HTTP authorization and database transitions.
- Foundation CI passed all eight jobs for the native lifecycle commit
  1add911. The CPU ONNX shadow increment verifies actual candidate and primary
  execution, observed disagreement, a controlled deadline, preserved primary
  output and persisted aggregate-only metrics. The mobile dashboard submits
  a model card and reads verified history through the authenticated API.
  Production canary and representative approval remain pending.
- Shadow migration 0016 passed PostgreSQL 17 upgrade, downgrade and
  re-upgrade. The local regression passed 117 tests with two optional
  PyTorch skips. Ruff, mypy and dashboard JavaScript syntax checks passed.
- All eight Foundation jobs passed for shadow commit acec479.
  [Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46300483695)
- Added a read-only Safety Graph in Decision Explorer and its backing API.
  It projects recorded evidence, model references, weighted contributions,
  policy snapshots, actors and authorized linked approval and review state.
  Historical signed passports remain readable, and invalid signatures
  reject graph reads. Deployment and reviewer attribution remain pending
  durable provenance. The local suite passed 117 tests with two optional
  PyTorch skips, and six focused authorization and signing tests passed.
  Chromium exercised graph expansion and assessment replay. Ruff, mypy
  and dashboard JavaScript syntax checks passed.
  [Graph contract](docs/decision-passports.md#safety-graph)

### Deployment Guardian continuation

- The remote development branch matched the supplied baseline 1e585d3.
  Preserved the earlier uncommitted worktree and used the clean takeover
  checkout. The baseline scan retained 56 release blockers and 54 HIGH
  findings. [Baseline Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46300876711)
- Implemented the advisory Deployment Guardian API with signed versioned
  history, signed model evidence references, role-based transitions, optimistic
  revisions, deterministic canary stages, per-revision health, automatic
  pause and idempotent transactional rollback. Production serving states
  remain unreachable. [API and workflow](docs/deployment-guardian.md)
- Migration 0017 passed upgrade, downgrade and re-upgrade on SQLite and
  disposable PostgreSQL 17. Fifteen focused tests passed, including real
  CPU ONNX shadow and canary execution, timeout pause, rollback and restart
  recovery. Live TypeScript integration passed all six tests. Ruff and mypy
  passed. [Synthetic CPU observations](docs/evidence/guardian-synthetic-cpu.json)
- Remaining work includes the Deployment Guardian workspace, reviewer and
  passport deployment provenance, drift and resource health integrations,
  shared-process tenant isolation, additional upstream integrations,
  representative validation and production release clearance.
- Full local regression passed 131 Python tests with two optional PyTorch
  skips, including Chromium desktop and mobile coverage. The final
  availability check passed 18 focused tests.
- All eight Foundation jobs passed for Guardian commit 2bf0b26. The
  image scan still recorded 56 release blockers including 54 HIGH.
  [Guardian Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46302125585)
- Added durable review attribution and linked it to the Decision Passport
  Safety Graph. Existing resolutions keep their existing outcome without
  inferred identity. New events record minimal structured reason codes
  and authorization provenance. Migration 0018 passed upgrade, downgrade
  and re-upgrade on SQLite and PostgreSQL 17. Seven targeted tests covered
  history, signature compatibility and tenant-scoped reads, and Chromium
  verified that the linked outcome appears in the graph.
- New Decision Passports can capture the matching Guardian revision, verified
  champion digest, configured candidate digest, approval and evaluation
  references, and actual champion-only execution. A signed ONNX integration
  verifies the historical graph and assessment replay after rollback.
- A fresh dependency audit passed all 13 profiles with the Guardian and
  reviewer changes. [Dependency CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46302359391)
- The reviewer provenance and signed deployment passport increments each
  passed all eight Foundation jobs. A full local regression of the signed
  passport increment passed 132 tests with two optional PyTorch skips.
  [Reviewer CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46302359111)
  [Signed deployment passport CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46302592151)
- Audited the 22 target pages against running dashboard workflows and
  their API coverage. Added Deployment Guardian to the existing UI using
  the shared Figma-aligned controls, including role-filtered transition
  choices and explicit revision confirmation. Playwright exercised real
  create-and-abort operations in desktop light mode and mobile dark mode
  and captured both screenshots. [Dashboard verification matrix](docs/dashboard-verification.md)

### Enterprise operations workspaces

- Verified the branch at 5b1dfd9 and preserved the earlier dirty worktree.
  Added Moderation Activity, Audit Timeline and Developer Integrations.
  The feeds read persisted evidence, use bounded SQL pagination, and export
  minimized displayed summaries. The integration status API excludes
  webhook destinations, credentials and payloads.
  [API and dashboard contracts](docs/operations-workspaces.md)
- Verified the authenticated feed contract on SQLite and PostgreSQL 17.
  The local suite passed 137 tests with two optional PyTorch skips. Chromium
  verified filtering, export, Passport navigation, audit attribution and
  integration status at desktop and mobile widths. Ruff and mypy passed.
  [Synthetic API timing samples](docs/evidence/workspaces-synthetic-api.json)
- Credential lifecycle events, standalone-job activity, webhook destination
  administration, several remaining dashboard connections and shared-process
  isolation remain open. No production promotion was enabled.
- Added a dedicated Safety Graph workspace with keyboard-expandable nodes
  and authorized JSON export. Extended the desktop and mobile Chromium
  operation flow to verify review-outcome expansion and downloads.
- Connected the Command Center to live model availability, queue depth,
  open review counts and recent Decision Passports. The desktop and mobile
  integration flow verifies the snapshot and links to existing workspaces.
- The priority workspaces and standalone Safety Graph passed all eight
  Foundation jobs. All 13 dependency audit profiles passed at the Command
  Center commit. The Command Center introduced an ambiguous browser-test
  locator for the existing Refresh control. The test now matches the
  connection button's exact accessible name.
  [Workspaces CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304260974)
  [Safety Graph CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304374501)
  [Dependency audit](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304477556)

### Release readiness and container security

- The development branch matched cd671a7 and Foundation CI passed. The
  baseline log reported 56 release blockers, including 54 HIGH. Direct
  artifact download was denied by the storage endpoint. The baseline
  image resolved to the same Trixie digest now pinned in the Dockerfile.
- Staged dependency installation in an isolated virtual environment and
  removed base-image package installers and bundled ensurepip wheels from
  the final filesystem. CI checks a read-only, capability-dropped migration
  and captures the final image identity, size, layers and package inventory.
- The security summary joins scanner findings to runtime inventory and
  preserves advisory, layer and fix metadata without exemptions. The
  eligibility report distinguishes stale evidence and outstanding approval.
  [Release blockers](docs/RELEASE_BLOCKERS.md)
- Implemented an opt-in shared API process that authenticates before
  selecting separately bound SQLite storage and runtime state. Startup
  rejects ambiguous tenant, credential and database identities. Integration
  covers cross-tenant decision lookup, graph, replay, activity, reviews
  and job lookup. Shared PostgreSQL, Redis and identity lifecycle remain
  open. [Shared API profile](docs/tenant-authorization.md#optional-shared-api-process)
- The staged image passed all eight Foundation jobs. Its fresh scan reported
  53 release blockers (all HIGH), down from 56. There were 226 total findings
  without a listed fix, zero with a listed fix, and 140 SBOM components.
  Direct artifact download returned HTTP 403, so the comparison relies on
  CI-generated summaries. TypeScript production dependency audit reported
  zero vulnerabilities. [Staged image CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46306018100)

### Runtime comparison and shared tenant backends

- Added a pinned Bookworm candidate beside the pinned Trixie baseline.
  Both use the same staged Dockerfile, read-only migration, readiness
  probe, SDK smoke test, Trivy scan and CycloneDX inventory. CI publishes
  image identity, size and probe time per profile. Trixie remains the
  default while compatibility and vendor findings are reviewed.
- Extended the shared gateway to pre-bound PostgreSQL databases with
  isolated engines and explicit login configuration. Added authenticated
  Redis support with distinct server identity checks and tenant-derived
  cache namespaces. Two-tenant local fixtures exercise the PostgreSQL
  HTTP flow and separate Redis servers. [Tenant setup](docs/tenant-authorization.md)
- Both pinned profiles passed the build, hardening, migration and SDK
  smoke checks in Foundation run 46307452885. The local regression passed
  141 tests with two PyTorch skips and one Redis fixture skip. The
  separate paired Redis run passed, and all six TypeScript tests passed
  against a live API. The PostgreSQL fixture also verified that one
  tenant's login cannot connect to the other's database.
- The matrix job names now use just the distribution name so CI logs can
  be retrieved when direct artifact access returns HTTP 403.
- The dedicated comparison job recovered the image evidence from Actions.
  Trixie returned 53 blockers and Bookworm returned 97. Retained Trixie.
  The shared startup regression verifies unbound databases remain unclaimed
  and encoded Redis default usernames are rejected. [Runtime comparison](docs/security-release.md#pinned-debian-runtime-comparison)

### Managed identity foundation

- Added opt-in per-tenant managed service users and expiring credentials
  with digest-only storage, atomic rotation, revocation, activation,
  deactivation and administrative history. Existing keyfile administrators
  remain the bootstrap and recovery authority.
- Verified migration 0019 upgrade, downgrade and re-upgrade on SQLite and
  PostgreSQL, managed key persistence across restart, role denial,
  rotation invalidation and shared API authentication.
  [Managed identity setup](docs/tenant-authorization.md#managed-service-identities)

### Credential scope and identity audit increment

- Added optional resource/action scope restrictions for managed credentials;
  effective access intersects the existing role matrix. Scoped rotations
  inherit or narrow permissions, and migration 0020 revokes active managed
  keys on downgrade to prevent silent expansion. Historical signed Principal
  fields remain unchanged. Added identity events to the tenant-filtered
  Audit Timeline with explicit unsigned status.
- Added integration assertions for scope enforcement, rotation, role denial,
  and audit projection. Fresh Foundation CI is required; no local runtime
  verification is claimed from the repository connector. Managed role
  changes, independent approval, sessions and resource budgets remain open.

- Added downgrade/re-upgrade regression for scoped keys and the dashboard
  Identity administration audit filter. Browser verification is pending.

### Scoped credentials, role approval and initial resource governance

- Added persistent credential scopes, role-ceiling checks, subset-only
  rotation and worker reauthorization for managed job credentials.
  Migrations 0020–0024 cover scopes, role changes, a tenant budget and
  job credential binding. Existing 0020 resource/action scopes retain their
  original semantics and a scoped rotation keeps its original format. Role transitions require a current matching
  role revision, revoke outstanding keys, and appear in Audit Timeline.
  Independent approval for role changes requires distinct keyfile
  administrators when enabled.
- The opt-in Resource Governor enforces a persisted fixed-window request
  rate, process-local request concurrency, per-tenant queued and leased
  job limits and a media request-body cap. Integration covers two bound
  SQLite and PostgreSQL databases, quota exhaustion, cancellation,
  request concurrency and quota persistence across restart. Browser
  sessions, the Identity Center, comprehensive resource quotas and fault
  recovery remain open.
- Synthetic Linux benchmark on CPython 3.12.14 used the in-process ASGI
  test client, SQLite, disabled workers and 300 sequential
  `GET /v1/status` requests per configuration after 25 warmup calls.

  | Configuration | P50 ms | P95 ms | P99 ms |
  | --- | ---: | ---: | ---: |
  | Single tenant, keyfile | 1.918 | 2.411 | 4.360 |
  | Single tenant, managed credential | 2.291 | 3.577 | 11.304 |
  | Two-tenant gateway, keyfile | 1.770 | 2.392 | 6.215 |
  | Two-tenant gateway, managed credential | 3.220 | 4.149 | 6.381 |
  | Two-tenant gateway, managed credential and governor | 5.155 | 7.146 | 13.782 |

  The median increase in this sample was 0.373 ms for managed
  authentication in single-tenant mode, 0.929 ms for managed traffic
  through the two-tenant gateway, and 1.935 ms with governor admission
  enabled in the gateway. These timings include test-client overhead.
  They use one warm instance and exclude network, inference and load.
- Engineering verification, security clearance, representative validation
  and production authorization remain independent. See the
  [authorization guide](docs/tenant-authorization.md) and
  [release blockers](docs/RELEASE_BLOCKERS.md).
- Local verification passed 116 Python regression tests with 23 optional
  skips, six targeted identity/audit/governor tests with PostgreSQL 17
  databases, and 11 live browser tests with one unavailable audio
  fixture. Desktop and mobile identity audit exercises verified
  success, scoped role denial and expiry. Ruff, mypy, the Python SDK
  suite and all six TypeScript tests passed, including the live test.

### Optional HTTPS browser sessions

- Migration 0025 adds tenant-bound, digest-only opaque sessions with fixed
  expiry and rotation. Managed credential status and current role are
  checked on each request. The profile uses host-only secure cookies,
  exact-origin validation, and a separate CSRF token. Keyfile administrators
  can inspect and terminate sessions. Settings exchanges managed keys
  in memory and supports account inspection, rotation and logout.
- The shared gateway selects a single bound tenant based on the session
  cookie when the request has no explicit API key. Tests cover tenant
  binding, bad origins and CSRF, logout, rotation, key revocation through
  role changes, user deactivation and restart. SQLite and PostgreSQL 17
  targeted tests and desktop/mobile Playwright against a local HTTPS
  fixture passed.
- The predecessor increment passed all ten Foundation jobs and all 13
  dependency audit profiles on GitHub. The Trixie scan retains 53 HIGH
  findings. The comparison job now emits each blocking identifier and
  its package and layer information for advisory review if direct artifact
  download is unavailable.
  [Foundation](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46366527329)
  · [Dependency audit](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46366722096)

### Identity Center and Trixie advisory review

- Added a Figma-backed Identity Center using the existing navigation,
  metric cards, semantic colors and controls. Its live APIs expose a
  minimized tenant overview, filtered user directory, attributed user
  history, role-specific scope selection, one-time issuance and rotation,
  independent role review, session inventory, and current budget
  utilization. Existing Audit Timeline supplies the paginated identity
  projection and displayed-page export. The first browser run after
  sessions exposed overlapping field labels. Unique session and role
  change labels restore the existing browser workflows.
- Desktop and mobile browser fixtures verify named administrator
  operations, independent approvals, session termination, isolation of
  prior key material from the rendered page, scoped denial and expiry.
- Correlated every remaining 53 Trixie entries with 13 Debian advisories.
  Each remains open for Trixie, with no fixed release version in the
  retrieved vendor evidence. The findings remain blocking.
  [Advisory and binary inventory](docs/trixie-blocker-review.md)

### SDK contracts, recovery checks and Release Trust Center

- Both SDKs now cover scoped credential administration, role changes,
  session administration, tenant configuration, audit and activity,
  graph inspection and release evidence. The local HTTP fixture passed
  three Python SDK tests and all eight TypeScript tests, including live
  denial and credential rotation.
- An online SQLite backup and restore retained ownership, scopes,
  passports, identity audit events and the tenant budget. The shared
  startup path refused the wrong keyfile or duplicate tenant. An injected
  tenant database lookup failure left the other tenant available and
  recovery restored access. A separate PostgreSQL 17 dump/restore
  preserved the owner binding and credential inventory.
- Release Trust Center consumes actual scan, CycloneDX, image and
  inventory files and rejects mismatched or stale evidence. Desktop
  and mobile displayed 53 blockers from the verified Foundation artifact.
  The pinned Cosign v3.1.6 verifier was independently authenticated
  and verified an upstream blob and named registry image by digest.
  Required attestations for that sample were unavailable; production
  eligibility remains false.
  [Release Trust Center](docs/release-trust-center.md)
- All ten Foundation jobs passed for the Identity Center increment.
  [Foundation](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46368024350)

### Expanded governance controls and reproducible CPU demonstration

- Expanded runtime tenant budgets for inference concurrency, moderation
  batch size, evaluation samples, candidate sampling, media job duration,
  job retention and webhook attempts. Existing caps remain in force.
  Integration observes concurrent inference denial, quota release, batch
  and evaluation limits, claimed media deadlines and webhook retry bounds.
- Added named policy author attribution in migration 0026, denial of
  self-review for newly attributed policy versions, a comparative Policy
  Simulation workspace and model review controls. SQLite and PostgreSQL 17
  policy approval tests passed. Desktop/mobile verified policy comparison
  and approval. Model browser coverage verifies ML engineer denial and
  independent rejection.
- Local runtime regression passed 130 tests with 16 optional skips using
  SQLite, PostgreSQL 17, separate named-ACL Redis 7.4 instances, signing and
  ONNX profiles. Browser regression passed 19 with one optional audio
  fixture skip. A controlled outage disabled connections and terminated
  existing sessions for one synthetic PostgreSQL database. Its requests
  failed closed, the other tenant remained available, and re-enabling
  connections restored access.
- The CPU demo verified identity, quota, signing, media evidence, audit,
  policy approval, cross-tenant lookup denial and both SDKs over a live
  gateway. It used a recovered Foundation bundle containing 53 blockers
  and verified that production eligibility stayed false. The separate
  ONNX fixture observed one scored sample in each of shadow and canary,
  and an 8.85 ms advisory rollback HTTP request. These measurements are
  specific to the constant-logit synthetic graphs.
  [Demonstration and setup](docs/governance-demo.md)
- The release and SDK increment passed all ten Foundation jobs.
  [Foundation](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46369223538)

### Distroless comparison and managed worker authorization

- Built and scanned a digest-pinned Linux amd64 Debian 13 distroless
  Python 3.13 candidate. SQLite migrations, HTTP readiness and benign
  moderation ran with a read-only root filesystem, dropped capabilities
  and an unprivileged user. The scan found 35 confirmed HIGH blockers
  with no listed fixes. Trixie remains the default with 53 HIGH
  blockers. The candidate is larger and real database, model and media
  compatibility remain to be verified for that image.
  [Actual scan and compatibility evidence](docs/distroless-runtime-candidate.md)
- Disabled managed-identity profiles now reject managed job execution
  at claim, with a SQLite restart regression. Scoped job tests passed.
- The typed governance demo increment passed all ten Foundation jobs.
  [Foundation](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46370873479)


### Transactional webhook resource admission

- Independently confirmed all ten Foundation jobs passed at 3aedffd
  ([run 46371538787](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46371538787)).
- Added opt-in per-tenant outbox pending and retained-row budgets. Admission
  uses the existing database delivery lock and rolls back the passport,
  review and idempotency record on exhaustion. Expired deliveries are purged
  before counting. Existing JSON budget rows receive bounded defaults.
- Connected aggregate counts and limits to Identity Center and TypeScript
  types. Added concurrent SQLite admission, idempotency, retention, and
  browser form assertions. Fresh CI is required; no local runtime test
  or PostgreSQL concurrency result is claimed for this increment.
- The connector cannot access the interrupted Codex workspace, and the
  current environment lacks Docker and direct Git DNS. Default Trixie
  remains blocked by the recorded 53 findings; distroless is experimental.


### Distroless compatibility CI continuation

- Added a separate experimental compatibility workflow for pinned base,
  ONNX and native audio variants, with optional manual CPU PyTorch testing.
  Each built profile is scanned independently and receives an inventory
  read from installed Debian metadata rather than requiring dpkg-query.
  The workflow exercises hardened SQLite migration, PostgreSQL migration
  and passport persistence, and Redis readiness and read/write access.
  ONNX and PyTorch use benign generated fixtures; the audio exercise
  checks decoding and CPU runtime availability, not pretrained ASR or
  external FFmpeg. CI results remain pending. Trixie is unchanged.

- The first outbox Foundation run passed browser, optional model, Redis
  and both container jobs but failed Ubuntu mypy on missing count mapping
  annotations (Windows was cancelled). Added explicit dictionary types;
  fresh regression verification remains pending. [First CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46372637516)

### Review workflow completion increment

- Added backward-compatible `/v1/reviews/page` with bounded keyset pagination,
  status/category filters and deterministic ordering. Connected reason selection
  and existing attributed resolution history to the queue; stale asynchronous
  responses are discarded after a filter or authentication change.
- Added API regressions for cursor validation, conflicting resolutions and
  tenant isolation, and desktop/mobile browser tests. Fresh CI pending.

- Independently confirmed all three experimental distroless compatibility
  jobs succeeded at 46e30d1 (run 46373091768). Optional PyTorch and full
  FFmpeg/video remain unverified; no default image change.

- Verified all ten Foundation jobs at 46e30d1. Experimental CI logs
  confirm 35 blockers and zero scanner-listed fixes per base, ONNX and
  media profile. No security clearance is implied.
- Extended both SDKs with review paging, reason-coded resolution and
  history methods, with contract tests and a TypeScript live API exercise.
  Added an additional dashboard stale-response guard. Fresh CI pending.

### Model inventory, privacy inventory and batch text increment

- Added bounded digest-keyset model-card pages, with family and effective lifecycle status filters (including expired and retired). Preserved existing list and operator authorization.
- Added minimized, unexpired privacy summary inventory with cursor paging and configured retention visibility; connected authorized deletion. No source text is persisted by this endpoint.
- Connected real bounded batch moderation to the text workspace. Added model, privacy and desktop/mobile batch regressions. Fresh CI required; no local execution claimed.

### Tenant-bound synthetic evaluation registry

- Added migration 0027, metadata-only bounded synthetic dataset registration, immutable canonical digest binding, paginated inventory and registered execution through the existing evaluation API. Existing role/scope and per-tenant database boundaries apply; representative datasets remain unsupported by HTTP evaluation.
- Connected the Evaluation Laboratory to registration and inventory controls. Added migration and API regressions for authorization, provenance conflicts, digest mismatch, pagination and absence of stored samples. New CI pending; no representative validation or local execution claimed.
