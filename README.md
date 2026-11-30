<div align="center">

<img src="docs/assets/kavachai-banner.svg" width="100%" alt="KavachAI — The trust layer for artificial intelligence">

# KavachAI

**Local-first AI safety · Multimodal moderation · Decision governance**

[![Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/foundation.yml/badge.svg?branch=codex%2Fkavachai-development)](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/foundation.yml)
[![Dependency audits](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/dependency-security.yml/badge.svg?branch=codex%2Fkavachai-development)](https://github.com/pushkkal0201-bit/KavachAI/actions/workflows/dependency-security.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&logo=fastapi&logoColor=white)
![ONNX](https://img.shields.io/badge/ONNX-CPU%20inference-0F766E?style=flat-square&logo=onnx&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-local%20runtime-2496ED?style=flat-square&logo=docker&logoColor=white)

[Quick start](#quick-start) · [Platform](#platform-at-a-glance) · [Architecture](#architecture) · [Dashboard](#operations-dashboard) · [Evidence](#measured-evidence) · [Release status](#security-and-limitations)

</div>

---

<table>
<tr>
<td align="center" width="25%"><h3>130</h3>Reported API tests passed<br><sub>16 optional skips · managed governance</sub></td>
<td align="center" width="25%"><h3>8 / 8</h3>Reported TypeScript tests passed<br><sub>Live API contract</sub></td>
<td align="center" width="25%"><h3>10 / 10</h3>Foundation CI jobs passed<br><sub><a href="https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46373091692">46e30d1</a></sub></td>
<td align="center" width="25%"><h3>13 / 13</h3>Dependency audit profiles<br><sub><a href="https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46370790036">5344565</a></sub></td>
</tr>
</table>

<sub>Recorded engineering snapshots from the managed governance and distroless increments; different optional profiles have different skip counts. Not representative model accuracy or production approval.</sub>

> [!IMPORTANT]
> **Engineering prototype · Production release blocked.** Deployment Guardian supports advisory shadow, canary and rollback. The active branch is `codex/kavachai-development`. See the [release blocker register](docs/RELEASE_BLOCKERS.md).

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

## Platform at a glance

<table>
<tr>
<td width="50%" valign="top"><h3>01 &nbsp; Multimodal Intelligence</h3>Text, image, audio and video analysis with configured local models.<br><br><a href="docs/text-moderation.md">Explore the technical guide</a></td>
<td width="50%" valign="top"><h3>02 &nbsp; Guardrails & Privacy</h3>Defensive checks, schema validation, permissions and redaction.<br><br><a href="docs/enterprise-guardrails.md">Explore the technical guide</a></td>
</tr>
<tr>
<td width="50%" valign="top"><h3>03 &nbsp; Decision Passport</h3>Signed evidence, policy snapshots and historical replay.<br><br><a href="docs/decision-passports.md">Explore the technical guide</a></td>
<td width="50%" valign="top"><h3>04 &nbsp; Safety Graph</h3>Authorized interactive evidence, model, deployment and review provenance.<br><br><a href="docs/operations-workspaces.md">Explore the technical guide</a></td>
</tr>
<tr>
<td width="50%" valign="top"><h3>05 &nbsp; Model Arena</h3>Digest-linked evaluation, model cards and champion–challenger comparison.<br><br><a href="docs/model-lifecycle.md">Explore the technical guide</a></td>
<td width="50%" valign="top"><h3>06 &nbsp; Deployment Guardian</h3>Real ONNX shadow and advisory canary, health gates and rollback.<br><br><a href="docs/deployment-guardian.md">Explore the technical guide</a></td>
</tr>
<tr>
<td width="50%" valign="top"><h3>07 &nbsp; Operations & Audit</h3>Live Command Center, activity, audit events and persistent drift.<br><br><a href="docs/dashboard-verification.md">Explore the technical guide</a></td>
<td width="50%" valign="top"><h3>08 &nbsp; Developer Hub</h3>Python and TypeScript SDKs, durable jobs and signed webhooks.<br><br><a href="sdk/README.md">Explore the technical guide</a></td>
</tr>
</table>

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
| MLOps | Native model registry, immutable model cards, independent advisory approval, signed comparisons, real ONNX shadow and advisory canary, transactional advisory rollback, local MLflow tracking and persistent Evidently drift |
| Dataset quality | Optional Fairlearn group diagnostics and Cleanlab review proposals |
| Operations | API-connected dashboard, Prometheus, provisioned Grafana, durable queue and optional Redis cache |
| Access control | Six roles, expiring API credentials, deployment-per-tenant database isolation, opt-in shared API with separately bound SQLite files (initial implementation), and policy approval |
| Developer tooling | Python and TypeScript SDKs, OpenAPI, idempotent decision submission and signed webhook delivery |

Features depend on configuration and optional runtime availability. Language identification is not toxicity detection. Representative multilingual model validation, automated enforcement, production serving promotion, full shared-process tenancy verification and identity lifecycle remain open.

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
    M --> DG["Deployment Guardian · advisory"]
    DG -. candidate only .-> Intake
    D --> SG["Safety Graph / Audit Timeline"]
    classDef core fill:#15373d,stroke:#6ac7c0,color:#eaf7f5
    classDef output fill:#183f37,stroke:#7bd6af,color:#ecfff7
    classDef governance fill:#26354a,stroke:#8aa5c8,color:#f1f5ff
    class API,Intake,E core
    class D,SG,H output
    class P,M,DG governance
```

The native policy, database and review system remain authoritative. Optional upstream integrations do not replace authorization or grant model approval.

### Decision Passports

A Decision Passport records the available evidence, artifact references, normalized risk categories, policy version, coverage and review link for a moderation request. With signing configured, the record can be verified against a trusted public key. Stored evidence can be replayed even after the original media job expires.

Signatures verify individual record integrity; they do not by themselves prove log completeness or model accuracy.

[Decision Passport guide](docs/decision-passports.md) · [Durable delivery](docs/decision-delivery.md)

### Deployment Guardian

```mermaid
flowchart LR
    A["Register"] --> B["Evaluate"] --> C["Independent advisory approval"] --> D["Shadow"] --> E["Advisory canary"] --> F["Health gate"]
    F -->|Sufficient evidence| E
    F -->|Measured degradation| G["Pause"] --> H["Rollback"]
    E -->|Authorized rollback| H
    classDef safe fill:#163b3a,stroke:#71ccb9,color:#eaf7f5
    classDef stop fill:#47352b,stroke:#dcab77,color:#fff4e6
    class A,B,C,D,E,F safe
    class G,H stop
```

The configured champion remains authoritative. Missing health evidence blocks progression. Advisory rollback disables candidate sampling; production serving promotion and rollback are not implemented.

[Deployment Guardian contract](docs/deployment-guardian.md)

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
| GET | `/v1/activity` | Filtered passport activity |
| GET | `/v1/audit-timeline` | Authorized audit events |
| GET | `/v1/integrations` | Role-scoped integration status |
| POST | `/v1/deployments` | Create advisory deployment |
| POST | `/v1/deployments/{id}/transitions` | Revision-checked transition |
| POST | `/v1/drift/references` | Register numeric reference window |
| POST | `/v1/drift/references/{id}/compare` | Compare current window |

OpenAPI is the authoritative request and response schema. Versioned routes accept `X-API-Key` when authentication is enabled; selected governance operations additionally require operator authorization.

## Operations dashboard

The same-origin HTML/CSS/JavaScript console uses a graphite and teal design system and connects to live backend APIs.

| Workspace | Connected capabilities |
| --- | --- |
| Command Center | Model availability, live queue and review counts, recent passports |
| Moderation Activity | Filtered saved passports, cursor pagination, JSON export |
| Media playgrounds | Local text, image, audio and video workflows |
| Decision Explorer / Safety Graph | Replay, signatures, persisted evidence and export |
| Model Registry / Model Arena | Cards, evaluation comparison, approvals and shadow metrics |
| Deployment Guardian | Health, signed history and role-gated advisory transitions |
| Audit Timeline | Persisted governance events and signature status |
| Developer Integrations | Role-filtered webhook status, SDK and OpenAPI links |
| Observability | Runtime snapshot and drift reports |

<div align="center">

<a href="https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304712159/artifacts/15327273517"><img src="https://img.shields.io/badge/Browser%20evidence-Desktop%20%26%20Mobile-0F766E?style=for-the-badge&logo=github" alt="View actual desktop and mobile browser captures"></a>
<a href="https://www.figma.com/design/6mkDcpKWU9Kn2G7CqF7XsT"><img src="https://img.shields.io/badge/Design%20reference-Figma-26354A?style=for-the-badge&logo=figma" alt="Figma design reference"></a>

</div>

[22-page dashboard audit](docs/dashboard-verification.md) · [Workspace API contracts](docs/operations-workspaces.md)

The browser evidence links to actual CI captures, which may require GitHub authentication. The Figma file is a design reference, not a product screenshot. Some workspace controls and browser coverage remain incomplete.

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

At [46e30d1](https://github.com/pushkkal0201-bit/KavachAI/commit/46e30d1240d29b1b35a5d77953e02976b886ce1f), all ten Foundation jobs passed. The latest completed [dependency audit](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46370790036) passed at 5344565. Passing dependency audits do not establish container security clearance.

[Foundation evidence](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46373091692) · [Governance demo](docs/governance-demo.md) · [Distroless experiment](docs/distroless-runtime-candidate.md)

The default Trixie runtime retains 53 HIGH blockers. The three experimental distroless base, ONNX and media profiles each recorded 35 blockers and passed scoped compatibility checks including hardened SQLite, PostgreSQL persistence and Redis. Full media execution and optional CPU PyTorch remain pending. The candidate is not approved as the default.

The managed governance increment passed 130 Linux API tests with 16
optional skips, 19 Playwright browser tests with one optional audio
fixture skip, three Python SDK tests, and eight TypeScript tests against
a live API. Coverage included SQLite, PostgreSQL 17, separate Redis
instances, and CPU ONNX exercises. See the [development evidence](DEVELOPMENT_PLAN.md).

<details>
<summary><b>Additional synthetic workload timings</b></summary>

| Test workload | Observed timing |
| --- | ---: |
| Advisory ONNX shadow, single observation | 3.39 ms |
| Advisory ONNX canary, single observation | 2.17 ms |
| Advisory rollback HTTP, single observation | 7.86 ms |
| Activity endpoint, median of 20 in-process samples | 2.89 ms |
| Audit timeline, same small fixture | 4.44 ms |
| Integrations, same small fixture | 2.35 ms |

[Guardian fixture](docs/evidence/guardian-synthetic-cpu.json) · [Workspace samples](docs/evidence/workspaces-synthetic-api.json)

These are constant-logit ONNX and small SQLite test-client workloads, not representative inference performance or a production SLA.

</details>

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

The opt-in managed identity profile supports scoped, expiring credentials
and independently approved role changes. An optional tenant Resource
Governor enforces request, queue and media body budgets in each bound
database. [Identity and resource configuration](docs/tenant-authorization.md)
· [CPU governance demonstration](docs/governance-demo.md)
· [Release Trust Center](docs/release-trust-center.md)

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

> [!WARNING]
> The last recorded baseline scan contains **56 release blockers (54 HIGH)**. Staged container hardening and runtime inventory improvements are being verified. No production approval is claimed.
>
> [Blocker register](docs/RELEASE_BLOCKERS.md) · [Baseline scan and SBOM](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304712159/artifacts/15327388216)


- The default local model decision is advisory REVIEW. Missing models, missing evidence or failed inference must not be interpreted as safe content.
- Keep service credentials, signing keys, datasets and model files outside the repository.
- Enable API authentication, isolate tenant deployments and restrict the database, dashboard, health and metrics endpoints to authorized networks.
- Media jobs temporarily retain inputs for processing and retry; logical deletion is not guaranteed storage-level erasure.
- No validated general-purpose moderation accuracy, Hindi toxicity accuracy, compliance certification or production SLA is claimed.
- Trivy scans and CycloneDX SBOMs are published in CI. Unresolved container findings remain under investigation; the production gate is blocked.
- An opt-in shared API with separately bound SQLite files is an initial implementation; shared PostgreSQL, Redis, credential lifecycle, full tenant isolation verification, production serving promotion and live cluster scaling remain open.

[Security and release gate](docs/security-release.md) · [Tenant authorization](docs/tenant-authorization.md) · [Privacy intelligence](docs/privacy-intelligence.md)

## Roadmap

| Milestone | Current direction |
| --- | --- |
| Multimodal core | Extend representative validation and coverage |
| Regional-language intelligence | Verify IndicLID release artifacts and Hindi classification separately |
| Model lifecycle | Advisory canary and rollback verified; production serving integration and authorization pending |
| Evaluation and monitoring | Verified-label calibration monitoring and alert validation |
| Enterprise dashboard | Complete remaining backend-connected workspaces |
| Governance | Extend initial shared API isolation and persistent credential lifecycle |
| Deployment | Verify optional serving infrastructure and autoscaling |
| Release | Resolve security blockers and publish reproducible evidence |

Track work in the [development plan](DEVELOPMENT_PLAN.md), [master specification](docs/MASTER_SPECIFICATION.md) and [upstream integration plan](docs/UPSTREAM_INTEGRATION_PLAN.md).

## Documentation

| Topic | Guide |
| --- | --- |
| Runtime and configuration | [Service guide](p0/README.md) |
| Text and media | [Text](docs/text-moderation.md) · [Audio](docs/audio-moderation.md) · [Video](docs/video-moderation.md) |
| Guardrails and privacy | [Enterprise guardrails](docs/enterprise-guardrails.md) · [Privacy](docs/privacy-intelligence.md) |
| Decisions and delivery | [Passports](docs/decision-passports.md) · [Delivery](docs/decision-delivery.md) · [Workspaces](docs/operations-workspaces.md) |
| Model governance | [Lifecycle](docs/model-lifecycle.md) · [Deployment Guardian](docs/deployment-guardian.md) |
| Interface | [Dashboard audit](docs/dashboard-verification.md) |
| Evaluation and upstream adapters | [Evaluation](docs/evaluation-governance.md) · [Upstream plan](docs/UPSTREAM_INTEGRATION_PLAN.md) · [OPA parity](docs/opa-parity.md) |
| Infrastructure | [PostgreSQL deployment](deploy/postgres/README.md) |
| Engineering and security | [Development plan](DEVELOPMENT_PLAN.md) · [Release gate](docs/security-release.md) · [Blockers](docs/RELEASE_BLOCKERS.md) |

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
