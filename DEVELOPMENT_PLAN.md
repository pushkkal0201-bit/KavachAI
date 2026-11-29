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
| P12 Dashboard | Pending | Pending | Pending | Pending | Backend-connected pages and browser tests |
| P13 Governance | In development | Integration verified | Pending | Pending | Tenant, identity and signed audit verification |
| P14 Integrations | Pending | Pending | Pending | Pending | SDK contracts, delivery and demo |
| P15 Release | Pending | Pending | Pending | Pending | Release criteria and deployment evidence |

## Evidence and blockers

- P0 Redis results expire and are keyed by an HMAC covering the artifact
  version, policy and text. Redis is optional. The database queue supports
  bounded admission, leases, cancellation and retries. SQLite API and recovery
  tests, concurrent admission tests and live Redis expiration and recovery tests
  passed locally. The current change has no live Kubernetes rollout evidence.
- P1 retains ordered batches, model token limits, inference deadlines and bounded
  in-flight work. The prior branch verification ran the pinned English
  `unitary/toxic-bert` checkpoint on CPU, returned all six expected scores and
  routed to REVIEW without calibration. It reported no accuracy or throughput.
- P1 and P8 now have a CPU context endpoint, persistent human review, optional
  language and ONNX adapters, and versioned offline evaluation. Tests exercised
  the actual local language detector and ONNX runtime with benign fixtures and
  verified held-out calculation without using the test split to set thresholds.
  Real ONNX checkpoint parity and representative calibration remain outstanding.
- P2 provides a stage-aware local guardrail provider and a verified HTTP endpoint.
  Heuristic signals and provider failure route to REVIEW. Validation and
  broader guardrail coverage are pending.
- P3 through P5 provide bounded local image, PCM WAV and video structure checks
  and email/phone redaction. Synthetic tests verify parsing and redaction. Media
  classification, timelines and broader personal-data coverage are pending.
- P6 and P7 persist immutable review-priority versions, support activation and
  rollback, and reproduce advisory assessments with per-signal contributions.
- P10 and P11 have bounded executor and queue behavior, controlled saturation
  and recovery coverage, and finite-label cache, queue and executor metrics.
  Deployment load testing and live alert delivery remain pending.
- P9 and P13 persist model provenance, expose registration and retirement with
  operator-scoped access, and verify signed lifecycle events. A tampered
  signature is rejected. Identity federation, tenants and release promotion
  remain pending.
- P1 model validation is blocked by unavailable representative, labeled target
  domain data. Validating release behavior requires approved validation and
  held-out datasets, model-specific thresholds, and measured results on the exact
  artifacts. Unvalidated configurations remain advisory.
- The master P2–P15 specification is absent from this checkout and its visible
  history. The phase descriptions in the task and existing repository are
  sufficient for scoped independent work. Full specification coverage requires
  the original document or its location.

### Deployment verification

- The Python 3.11 CPU image built successfully. Alembic upgraded SQLite
  inside a read-only container with a writable temporary database mount.
- The PostgreSQL and Redis Compose profile started and returned HTTP 200
  from `/ready` with both dependency checks healthy. The test profile was
  stopped and its disposable volumes removed.
- Compose validated the combined base, PostgreSQL and observability
  configuration. Live Grafana scraping and Kubernetes rollout remain pending.
- The local suite passed 24 tests on Python 3.12. Ruff's E4, E7, E9 and F
  checks passed. CI runs Linux and Windows separately.
