<div align="center">

# KavachAI

**The trust layer for artificial intelligence.**

Local-first AI safety, multimodal moderation and decision governance.

[![Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/foundation.yml/badge.svg?branch=codex%2Fkavachai-development)](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/foundation.yml?query=branch%3Acodex%2Fkavachai-development)
[![Dependency audits](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/dependency-security.yml/badge.svg?branch=codex%2Fkavachai-development)](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/dependency-security.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
![Runtime](https://img.shields.io/badge/Runtime-CPU--first-0F766E)

[Quick start](#quick-start) · [Architecture](#architecture) · [Capabilities](#capabilities) · [Benchmarks](#measured-evidence) · [Documentation](#documentation)

</div>

> **Development status:** Functional research and engineering prototype. The active development branch is `codex/kavachai-development`. Model outputs remain advisory unless independently validated and approved; production release is not approved.

## Why KavachAI?

A classifier can identify a potential risk, but a real AI application also needs to know why the risk was flagged, which policy applies, whether evidence is missing, who can review the decision, and how model behavior changes over time.

KavachAI brings these concerns together in one local-first service. It accepts text and media, runs configured local models and safety checks, combines evidence, records review decisions and makes evaluation and monitoring available to operators.

| Problem | KavachAI approach |
| --- | --- |
| Fragmented text, image, audio and video safety tools | Shared API and multimodal evidence pipeline |
| Sensitive data in AI applications | Local privacy detection, masking and redaction |
| Untrusted instructions and malformed AI output | Defensive input/output guardrails and schema validation |
| Inconsistent moderation policies | Immutable policy versions, simulation and approval |
| Decisions that cannot be explained or reproduced | Evidence-backed Decision Passports and historical replay |
| Model degradation and uneven language performance | Held-out evaluation, group metrics and numeric drift monitoring |
| Dependence on external inference services | CPU-first local runtime with optional accelerators |

Potential applications include community moderation, AI assistants, educational platforms and internal enterprise AI workflows. These are intended use cases, not claims of deployment by customers.

## Capabilities

| Area | Current implementation |
| --- | --- |
| Text intelligence | Local Transformers and ONNX inference, ordered batch requests, contextual advisory routing |
| Image intelligence | Local image scoring, OCR, perceptual fingerprints and metadata checks |
| Audio and video | faster-whisper speech recognition, bounded FFmpeg processing, timestamped evidence and durable jobs |
| LLM safety | Stage-specific guardrails, local JSON Schema validation, permission and approval checks |
| Privacy | Pattern-based redaction, optional spaCy/Presidio entity detection, masking and retention controls |
| Decision intelligence | Cross-modal category aggregation, coverage reporting, disagreement signals and linked human review |
| Policy governance | Versioned review-priority policies, comparison, simulation, activation and rollback |
| Provenance | Persistent Decision Passports, optional Ed25519 signatures, historical key verification and replay |
| Evaluation | Dataset digest and provenance, held-out metrics, calibration diagnostics, report comparison and exports |
| MLOps | Native model registry, immutable model cards, independent advisory approval, signed comparisons, local MLflow tracking and persistent Evidently drift |
| Dataset quality | Optional Fairlearn group diagnostics and Cleanlab review proposals |
| Operations | API-connected dashboard, Prometheus, provisioned Grafana, durable queue and optional Redis cache |
| Access control | Six roles, expiring API credentials, deployment-per-tenant database isolation and policy approval |
| Developer tooling | Python and TypeScript SDKs, OpenAPI, idempotent decision submission and signed webhook delivery |

Features depend on configuration and optional runtime availability. Language identification is not toxicity detection. Representative multilingual model validation, automated enforcement, full model deployment orchestration and shared-process tenancy are still open.

## Architecture

```mermaid
flowchart TD
    Client["Application / SDK / Operations dashboard"] --> API["FastAPI · request validation · authorization"]
    API --> Intake["Bounded inference and durable jobs"]
    Intake --> T["Text · Transformers / ONNX"]
    Intake --> I["Image · classifier / OCR"]
    Intake --> A["Audio · faster-whisper"]
    Intake --> V["Video · FFmpeg / sampled frames"]
    API --> G["Guardrails and privacy checks"]
    T --> E["Normalized evidence and coverage"]
    I --> E
    A --> E
    V --> E
    G --> E
    E --> P["Versioned native policy"]
    P --> D["Advisory decision passport"]
    D --> R["Human review"]
    D --> S["SQLite / PostgreSQL"]
    R --> S
    S --> H["Historical replay and signature verification"]
    Intake -. optional .-> C["Redis cache"]
    T -. offline evaluation .-> M["Evaluation and model registry"]
    M -. optional .-> F["Fairlearn / MLflow / Cleanlab"]
    M -. numeric monitoring .-> N["Evidently"]
    API --> O["Prometheus / Grafana"]
    N --> O
```

The native policy, database and review system remain authoritative. Optional upstream integrations do not replace authorization or grant model approval.

### Decision Passports

A Decision Passport records the available evidence, artifact references, normalized risk categories, policy version, coverage and review link for a moderation request. With signing configured, the record can be verified against a trusted public key. Stored evidence can be replayed even after the original media job expires.

Signatures verify individual record integrity; they do not by themselves prove log completeness or model accuracy.

[Decision Passport guide](docs/decision-passports.md) · [Durable delivery](docs/decision-delivery.md)

## Quick start

Clone the active development branch:

```bash
git clone --branch codex/kavachai-development https://github.com/pushkkal0201-bit/KavachAI.git
cd KavachAI
```

### Option 1 — Docker

Requires Docker with Compose. From the repository root:

```bash
cd p0
docker compose up --build
```

Compose migrates the local SQLite database before starting the API. The default container binds to loopback and does not include heavyweight models or FFmpeg.

### Option 2 — Windows

Requires Python 3.11 or a compatible newer version. From PowerShell in the repository root:

```powershell
powershell -File scripts/setup.ps1
cd p0
.\.venv\Scripts\python.exe -m uvicorn main:app
```

### Option 3 — Linux / macOS

```bash
sh scripts/setup.sh
cd p0
.venv/bin/python -m uvicorn main:app
```

The setup scripts create a virtual environment, install base dependencies and run Alembic migrations. Windows and Linux are covered by foundation CI; macOS is not independently verified.

| Local endpoint | Purpose |
| --- | --- |
| http://127.0.0.1:8000/dashboard/ | Operations dashboard |
| http://127.0.0.1:8000/docs | Interactive OpenAPI documentation |
| http://127.0.0.1:8000/ready | Database and dependency readiness |
| http://127.0.0.1:8000/metrics/ | Prometheus metrics |

No API subscription, GPU or external model download is required to start the base service. Without a configured model, moderation deliberately returns `REVIEW` rather than inventing a classification.

### First request

```bash
curl -X POST http://127.0.0.1:8000/v1/moderate \
  -H "Content-Type: application/json" \
  -d '{"text":"The garden opens on Saturday."}'
```

In PowerShell:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/moderate `
  -ContentType "application/json" `
  -Body '{"text":"The garden opens on Saturday."}'
```

For a persistent passport and review record, submit the same benign text to `POST /v1/decisions`. Fetch the generated ID and use the decision replay endpoint to inspect stored evidence.

## Configure local models

Install optional dependencies in the appropriate environment. Supply trusted, locally stored artifacts with reviewed licenses and known digests. Do not commit model weights or private configuration.

| Profile | Runtime and configuration |
| --- | --- |
| Text | `p0/requirements-model.txt`, CPU PyTorch, `KAVACH_MODEL_PATH` |
| ONNX | `p0/requirements-onnx.txt`, `KAVACH_ONNX_GRAPH` and local tokenizer/model configuration |
| Image | Local image classifier and processor, `KAVACH_IMAGE_MODEL_PATH`, optional weight SHA-256 |
| Audio/video | `p0/requirements-audio.txt`, verified local Whisper manifest, optional FFmpeg |
| Language | Lingua by default when installed; optional IndicLID first-stage fastText adapter with verified local artifacts |
| Privacy | Optional spaCy or Presidio profile and reviewed local NER configuration |
| Evaluation | Separate Fairlearn, Cleanlab and MLflow environments |
| Drift | Evidently profile and `KAVACH_DRIFT_MONITORING=true` for persistent reports |
| Signing | Optional cryptography profile and protected Ed25519 key files |

Set `KAVACH_MODEL_DEVICE=cpu` (the default) for CPU execution. CUDA is optional and requires a compatible PyTorch build. On a machine with limited disk space, keep model files and dependency caches on a drive with sufficient free capacity.

See [text setup](docs/text-moderation.md), [audio setup](docs/audio-moderation.md), [video setup](docs/video-moderation.md), [IndicLID setup](docs/indiclid-integration.md) and the [service guide](p0/README.md) for exact installation and environment settings.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/v1/status` | Model and policy status |
| POST | `/v1/moderate` | Text moderation |
| POST | `/v1/moderate/batch` | Ordered text batch |
| POST | `/v1/moderate/context` | Advisory contextual moderation |
| POST | `/v1/media/image/analyze` | Image analysis and evidence |
| POST | `/v1/jobs` | Durable moderation job |
| GET | `/v1/jobs/{id}` | Job status |
| POST | `/v1/jobs/{id}/cancel` | Cancel job |
| POST | `/v1/jobs/{id}/retry` | Retry failed job |
| POST | `/v1/guardrails/check` | Input/output safety checks |
| POST | `/v1/guardrails/check/structured` | Output schema validation |
| POST | `/v1/privacy/redact` | Contact redaction |
| POST | `/v1/decisions` | Create a decision passport |
| POST | `/v1/decisions/{id}/replay` | Replay stored evidence |
| GET | `/v1/decisions/{id}/verify` | Verify optional signature |
| POST | `/v1/policies` | Create policy version |
| POST | `/v1/evaluations` | Versioned synthetic evaluation |
| GET | `/v1/evaluations/{id}/compare/{candidate}` | Compare evaluation runs |
| GET | `/v1/models` | Model registry (operator access) |
| POST | `/v1/drift/references` | Register numeric reference window |
| POST | `/v1/drift/references/{id}/compare` | Compare current window |

OpenAPI is the authoritative request and response schema. Versioned routes accept `X-API-Key` when authentication is enabled; selected governance operations additionally require operator authorization.

## Operations dashboard

The same-origin web dashboard connects to actual service APIs for moderation playgrounds, guardrails, privacy, review, decision replay, policy management, model registration, evaluation comparison and system monitoring. Its light and dark semantic colors are based on the existing interface design.

[Desktop and mobile browser-test evidence](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46298117443) · [Editable design reference](https://www.figma.com/design/6mkDcpKWU9Kn2G7CqF7XsT)

The full enterprise workspace specification is tracked in [the master specification](docs/MASTER_SPECIFICATION.md). The linked Figma file is a design reference, not a deployed dashboard screenshot.

## Evaluation and MLOps

KavachAI separates evaluation from live decisions:

1. Register a dataset's source, license, immutable revision and digest.
2. Use separate validation and held-out test splits.
3. Select candidate thresholds using validation data only.
4. Measure precision, recall, F1, AUROC, average precision and Brier score where defined.
5. Compare reports only when the dataset and evaluation protocol match.
6. Review uncertainty, language-group performance and candidate regressions before any promotion.

Optional adapters add local MLflow experiment tracking, Fairlearn language-group diagnostics, Cleanlab label-quality proposals, and Evidently prediction/feature drift. Persistent drift reports use explicitly submitted numeric windows; automatic sampling and verified-label calibration monitoring remain pending.

[Model lifecycle](docs/model-lifecycle.md) · [Evaluation governance](docs/evaluation-governance.md) · [Fairlearn](docs/fairlearn-integration.md) · [Dataset quality](docs/dataset-quality.md) · [MLflow and Evidently](docs/upstream-mlops.md)

## Measured evidence

The following observations are recorded engineering results, not representative model accuracy or production capacity estimates.

| Workload | Observed result | Evidence |
| --- | ---: | --- |
| Pinned Toxic-BERT CPU vs ONNX, benign fixture | Maximum score difference 1.28 × 10⁻⁹ | [Checkpoint CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293931509) |
| Pinned image classifier, synthetic landscape | 239 ms inference | [Checkpoint CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293931509) |
| Whisper Tiny, generated speech | 1.783 s job wall time | [Checkpoint CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293931509) |
| Fairlearn, 5,000 numeric observations | 65.30 ms Linux / 79.11 ms Windows median | [Fairlearn CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46294889760) |
| MLflow, local aggregate experiment write | 20.085 ms Linux / 177.739 ms Windows median | [MLflow CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46295961165) |
| Evidently, two 5,000-score windows | 39.561 ms Linux / 33.354 ms Windows median | [Evidently CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46297061161) |

These measurements come from different workloads, runtimes and runners; they are not directly comparable. See the linked artifacts and [development plan](DEVELOPMENT_PLAN.md) for versions, fixture details and limitations.

### Verification snapshot

At commit [497d99f](https://github.com/pushkkal0201-bit/KavachAI/commit/497d99ffac86b058e7aa6596b7aacc03fe33e5e9), all eight foundation CI jobs passed. At [70cba61](https://github.com/pushkkal0201-bit/KavachAI/commit/70cba61635ea74891220899d0c2e531d2c50ebb0), all thirteen resolved dependency profiles passed their separate audits. The development log records 113 combined local tests passed with two optional PyTorch tests skipped in the OPA increment.

[Foundation results](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46298117443) · [Dependency audits](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46297762314)

A passing dependency audit does not establish container security clearance.

## Deployment profiles

| Profile | Use |
| --- | --- |
| Base | Local SQLite and a CPU-first API |
| PostgreSQL / Redis | Persistent shared database, optional cache and durable jobs |
| Observability | Provisioned Prometheus and Grafana |
| Kubernetes | Optional PostgreSQL-backed API and worker manifests; live cluster validation pending |

From `p0`, set a strong URL-safe `KAVACH_DB_PASSWORD` in the environment before running:

```bash
docker compose -f compose.yaml -f compose.postgres.yaml up --build
```

For observability, set a strong local `GRAFANA_PASSWORD`, then:

```bash
docker compose -f compose.yaml -f compose.observability.yaml up --build
```

Prometheus is exposed locally on port 9090 and Grafana on port 3000. Configure authentication before using any deployment beyond a private test machine. See the [deployment guide](deploy/postgres/README.md) and [service guide](p0/README.md) for resource limits and configuration.

## Developer SDKs and testing

Python SDK, from the repository root in your selected environment:

```bash
python -m pip install ./sdk
kavachai-smoke --url http://127.0.0.1:8000
```

TypeScript SDK (Node.js 20+):

```bash
cd sdk-typescript
npm ci
npm test
npm pack
```

See [Python SDK](sdk/README.md) and [TypeScript SDK](sdk-typescript/README.md). The smoke command requires a running migrated service and enabled worker.

For local service tests:

```bash
cd p0
python -m pip install -r requirements.txt
python -m pytest -q
```

Use the setup environment, migrate the database for live service testing, and install only the optional profiles required by the selected tests. Optional tests can skip if a runtime is absent; inspect skip counts rather than treating them as successful inference.

## Repository layout

```text
KavachAI/
├── p0/                     API, inference, governance, migrations, dashboard
├── sdk/                    Python client and smoke tests
├── sdk-typescript/         TypeScript client and contract tests
├── deploy/                 Optional Kubernetes profiles
├── scripts/                Windows and Linux setup
├── docs/                   Architecture, evaluation, integrations and security
├── .github/workflows/       Regression, runtime and security CI
├── AGENTS.md               Development continuity rules
└── DEVELOPMENT_PLAN.md     Implementation and verification evidence
```

## Security and limitations

- The default local model decision is advisory REVIEW. Missing models, missing evidence or failed inference must not be interpreted as safe content.
- Keep service credentials, signing keys, datasets and model files outside the repository.
- Enable API authentication, isolate tenant deployments and restrict the database, dashboard, health and metrics endpoints to authorized networks.
- Media jobs temporarily retain inputs for processing and retry; logical deletion is not guaranteed storage-level erasure.
- No validated general-purpose moderation accuracy, Hindi toxicity accuracy, compliance certification or production SLA is claimed.
- Trivy scans and CycloneDX SBOMs are published in CI. Unresolved container findings remain under investigation; the production gate is blocked.
- Shared-process tenancy, full identity federation, production model promotion, live canary/rollback and cluster scaling verification remain roadmap work.

[Security and release gate](docs/security-release.md) · [Tenant authorization](docs/tenant-authorization.md) · [Privacy intelligence](docs/privacy-intelligence.md)

## Roadmap

| Milestone | Current direction |
| --- | --- |
| Multimodal core | Extend representative validation and coverage |
| Regional-language intelligence | Verify IndicLID release artifacts and Hindi classification separately |
| Model lifecycle | Approval-backed champion/challenger, shadow, canary and rollback |
| Evaluation and monitoring | Verified-label calibration monitoring and alert validation |
| Enterprise dashboard | Complete remaining backend-connected workspaces |
| Governance | Extend identity lifecycle and tenant isolation |
| Deployment | Verify optional serving infrastructure and autoscaling |
| Release | Resolve security blockers and publish reproducible evidence |

Track work in the [development plan](DEVELOPMENT_PLAN.md), [master specification](docs/MASTER_SPECIFICATION.md) and [upstream integration plan](docs/UPSTREAM_INTEGRATION_PLAN.md).

## Documentation

| Topic | Guide |
| --- | --- |
| Runtime and configuration | [Service guide](p0/README.md) |
| Text and media | [Text](docs/text-moderation.md) · [Audio](docs/audio-moderation.md) · [Video](docs/video-moderation.md) |
| Guardrails and privacy | [Enterprise guardrails](docs/enterprise-guardrails.md) · [Privacy](docs/privacy-intelligence.md) |
| Decisions and delivery | [Passports](docs/decision-passports.md) · [Delivery](docs/decision-delivery.md) |
| Evaluation and upstream adapters | [Evaluation](docs/evaluation-governance.md) · [Upstream plan](docs/UPSTREAM_INTEGRATION_PLAN.md) · [OPA parity](docs/opa-parity.md) |
| Infrastructure | [PostgreSQL deployment](deploy/postgres/README.md) |
| Engineering and security | [Development plan](DEVELOPMENT_PLAN.md) · [Release gate](docs/security-release.md) |

## Attribution and licensing

KavachAI integrates independently maintained projects including Transformers, ONNX Runtime, faster-whisper, Fairlearn, MLflow, Evidently, IndicLID, Cleanlab, OPA, FastAPI, PostgreSQL, Redis, Prometheus and Grafana. Each project retains its own license and attribution requirements; model weights and datasets may have separate terms. See the [upstream integration plan](docs/UPSTREAM_INTEGRATION_PLAN.md) for project-specific assessments.

A root project license has not yet been selected. Public repository access should not be treated as permission to redistribute the project.

---

<div align="center">

**KavachAI — Detect. Explain. Govern.**

Local-first AI safety, built around evidence rather than blind trust.

</div>

[Deployment Guardian](docs/deployment-guardian.md) documents the native
advisory canary API, health gates and transactional rollback.
