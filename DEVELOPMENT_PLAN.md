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

| Phase | State | Verification gate |
| --- | --- | --- |
| P0 Foundation | In progress | Compatibility, health probes, migration and deployment checks |
| P1 Text | In progress | Bounded local inference, policy tests and real-model evaluation evidence |
| P2 Guardrails | Pending | Defensive fixture tests and provider contracts |
| P3 Images | Pending | Validated image pipeline and licensed evaluation |
| P4 Audio/video | Pending | Bounded processing and timeline fixtures |
| P5 Privacy | Pending | Synthetic entity, redaction and retention tests |
| P6 Policies | Pending | Versioning, rollback and deterministic replay |
| P7 Risk | Pending | Signal aggregation and decision provenance tests |
| P8 Evaluation | Pending | Reproducible datasets, metrics and reports |
| P9 MLOps | Pending | Integrity, approval and lifecycle evidence |
| P10 Inference | Pending | Queue, worker and controlled saturation tests |
| P11 Reliability | Pending | Live dashboards, alerts and recovery |
| P12 Dashboard | Pending | Backend-connected pages and browser tests |
| P13 Governance | Pending | Tenant, identity and signed audit verification |
| P14 Integrations | Pending | SDK contracts, delivery and demo |
| P15 Release | Pending | Release criteria and deployment evidence |

## Verified work and phase gates

- P0 integrates both open PRs on the development branch. Existing moderation,
  API authentication, request-size controls and Prometheus metrics pass
  regression tests. SQLite migration upgrade and downgrade tests pass.
  Redis queues/caching and a live Kubernetes rollout are pending.
- P1 adds ordered batches, category mapping, model token limits, an inference
  response deadline and bounded in-flight work. The pinned English
  `unitary/toxic-bert` checkpoint ran on CPU and returned all six expected
  scores. It routed to REVIEW without a calibrated policy. Tests use benign
  synthetic text. The smoke test records no accuracy or throughput claim.
- P1 remains partial. Validated spam, harassment and multilingual coverage,
  context modeling, calibrated uncertainty, ONNX compatibility and a
  persistent human review queue are pending. The repository has no approved
  representative dataset or validated thresholds for the target domain.
- P2–P15 remain pending under the requested phase gates. Existing Kubernetes
  and Grafana files from PR #1 are foundation work. Later phase verification
  remains pending.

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
