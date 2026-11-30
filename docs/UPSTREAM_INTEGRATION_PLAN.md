# KavachAI upstream integration plan

Audit date: 2026-11-29. Development baseline: [eda640b](https://github.com/pushkkal0201-bit/KavachAI/commit/eda640bd849f64d33c73e20aa0614c496e8e432b).
Read AGENTS.md, DEVELOPMENT_PLAN.md, MASTER_SPECIFICATION.md, the service
and root README, relevant evaluation code, dependency manifests, deployment
manifests and security evidence. This is a committed-source audit, not access
to the developer's uncommitted local workspace. Upstream GitHub repository
metadata, default-branch READMEs and selected package/deployment manifests
were inspected on the audit date. Default-branch links are discovery sources,
not approved version pins. Exact release dependency resolution, artifact
digests, licenses, advisories and integration tests remain admission gates.

## Current architecture and gaps

- FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite/Postgres, Redis (optional):
  retain these as the local-first system of record. Keep durable queue,
  bounded inference, retention, operator and tenant controls intact.
- Text: local safetensors Transformers/ONNX, Lingua language detection and
  advisory routing. English Toxic-BERT verified previously; Hindi classification
  and representative validation pending. IndicLID detects language, not toxicity.
- Audio/video: faster-whisper is **already integrated** via requirements-audio.txt,
  audio_model.py, audio_worker.py and pinned Tiny manifest. Preserve existing
  worker timeouts, digest verification, and no-network operation.
- Policies/reviews: native versioning, approvals, replay, decision passports,
  human review and signed events; no need to replace with a separate platform.
- Evaluation: native held-out calibration/ranking metrics, dataset provenance
  and comparison. CI at eda640b had one failing comparison test and 78 passing,
  11 skipped in Linux; Windows cancelled. Fix before further expansion.
- MLOps: registered/retired artifacts, signed events and local model provenance;
  no approved live deployment lifecycle, drift baseline or progressive rollout.
- Deployment: optional KEDA PostgreSQL backlog manifest already exists in
  deploy/postgres/worker-scaling.yaml. Manifest rendering is not a live rollout.
- Security: previous eight dependency profiles passed at 283d278, but 54 HIGH
  image findings remain in the recorded scan. No production approval. Keep
  all unvalidated models advisory and never turn a missing signal into ALLOW.

## License and security admission

GitHub metadata lists Apache-2.0, MIT and BSD-3-Clause for the candidates below
except IndicLID, whose README declares MIT for code and models but lacks a
root license file in the inspected tree. KavachAI's audited tree also lacks a
root LICENSE or NOTICE. Consequently no blanket downstream redistribution
compatibility conclusion or automatic license selection is warranted. Owner
must select a project license and verify contributor rights before distribution.
Permissive licenses generally permit modular use with their conditions:
retain copyright and license texts, Apache NOTICE where applicable, modification
notices and patent terms; retain BSD non-endorsement terms. Assess each selected
release, transitive dependency, binary image, model and dataset separately.
An upstream code license does not establish dataset/model rights or permission
to redistribute images. Do not copy upstream implementation or install scripts
into KavachAI. No external dataset has been registered or downloaded in this audit.

## Project assessment

| Upstream (source) | Capability and KavachAI fit | License (repository metadata or stated) | Dependencies / deployment | Security / integration boundary | Priority / disposition |
| --- | --- | --- | --- | --- | --- |
| [ROOST Osprey](https://github.com/roostorg/osprey/blob/main/README.md) | Real-time event rules, entity labels, investigations, custom SML rules/UDFs; complements P6/P7 behavioral event analysis | Apache-2.0 | Python services, Kafka, Druid, ZooKeeper, Postgres and object storage in [demo compose](https://github.com/roostorg/osprey/blob/main/docker-compose.yaml); UI and worker overhead | Separate trusted service; send opaque event IDs and minimized structured signals only; UDFs are trusted operator code; no raw content export; isolate rule testing, prevent auto-enforcement | P2: optional event sink after canonical decision contract, dedup and authorization. No mandatory Kafka/Druid |
| [ROOST Coop](https://github.com/roostorg/coop/blob/main/README.md) | Review routing, moderation operations, analytics, REST/GraphQL; complements P12/P13 review queue | Apache-2.0 | Node server/worker, Vite SPA/nginx, Postgres, Redis, ScyllaDB, ClickHouse per [Docker guide](https://github.com/roostorg/coop/blob/main/docs/development/docker.md) | Separate tenant credentials, scoped review IDs, idempotent action callbacks; no imported demo secrets; restrict reviewer access and retention; only harmless fixtures | P2: optional review bridge; preserve native queue and UI |
| [AI4Bharat IndicLID](https://github.com/AI4Bharat/IndicLID/blob/master/README.md) | 22 Indian languages, 47 native/Latin/other classes; maps hin_Deva/hin_Latn to hi without losing script provenance; P1/P8 | MIT declared in README for code/models; explicit release rights check pending | FastText native/roman classifiers; Transformers/PyTorch for slower stage; sizable model files and potentially nontrivial Windows builds | No arbitrary model deserialization, network fetch at inference or unverified weights. Preserve uncertainty and code-mixed limitations. Language is not a risk label | P1: optional local detector adapter after exact release artifact and license review; compare Lingua on benign en/hi/romanized samples |
| [Unitary Detoxify](https://github.com/unitaryai/detoxify/blob/master/README.md) | Toxicity and bias-focused variants; candidate model adapter P1/P8; existing Toxic-BERT overlaps original | Apache-2.0 | [Package](https://github.com/unitaryai/detoxify/blob/master/pyproject.toml): Python >=3.10, torch, Transformers, sentencepiece; additional training extras | Avoid checkpoint pickle loads, automatic downloads, unvalidated thresholds and assumptions about fairness; verify safetensors or approved safe conversion; documented multilingual languages do not include Hindi | P1: evaluate only safely serialized, license-verified checkpoints; no duplicate mandatory stack |
| [MLflow](https://github.com/mlflow/mlflow/blob/master/README.md) | Experiment tracking, registry, lineage, evaluation, model versions; P8/P9 | Apache-2.0 | [Manifest](https://github.com/mlflow/mlflow/blob/master/pyproject.toml): Python >=3.11, scientific/SQL/web stack; optional skinny client/local tracking | Metrics-only export; no autologged prompts or artifacts, untrusted model loading, arbitrary artifact URI or cloud dependence. Isolate tracking store and require authentication if networked | P1: optional offline tracking adapter after Fairlearn; native registry remains approval authority |
| [Evidently](https://github.com/evidentlyai/evidently/blob/main/README.md) | Data/prediction drift, model reports and monitoring P8/P9/P11 | Apache-2.0 | [Manifest](https://github.com/evidentlyai/evidently/blob/main/pyproject.toml): Python >=3.10, NumPy/pandas/SciPy/sklearn, statsmodels/plotly; optional LLM and cloud extras | Disable telemetry, no external judge or raw text; compare numeric features/scores on bounded windows, distinguish drift from actual accuracy degradation | P1: offline optional drift adapter, retain Prometheus and local baselines |
| [Fairlearn](https://github.com/fairlearn/fairlearn/blob/v0.15.0/README.rst) | MetricFrame group comparisons; P8 language-quality disparities with labeled held-out rows | MIT | [v0.15.0 manifest](https://github.com/fairlearn/fairlearn/blob/v0.15.0/pyproject.toml): Python >=3.11, NumPy, pandas, SciPy, sklearn, narwhals; CPU | Offline only, supplied language groups not inferred demographic traits, suppress small groups and undefined metrics; no fairness certification | P1 first: optional numeric group-metric adapter, tests and separate dependency audit |
| [Cleanlab](https://github.com/cleanlab/cleanlab/blob/master/README.md) | Label-quality and outlier triage; P8 dataset review | Apache-2.0 | [Manifest](https://github.com/cleanlab/cleanlab/blob/master/pyproject.toml): Python >=3.10, NumPy/pandas/sklearn/tqdm/termcolor; optional extras | Use out-of-fold probabilities; label suggestions never automatically change source data or held-out labels; avoid cloud extras | P2: offline per-category binary label-quality review after dataset approval |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/README.md) | CTranslate2 ASR with CPU INT8 and timestamped segments; P4 already present | MIT | Python >=3.9, CTranslate2, PyAV, tokenizer/HF; optional CUDA/cuDNN GPU setup | Preserve bounded child process and pinned model manifest, no runtime downloads; separately audit native libraries and weights | P0 maintain existing adapter; reverify real smoke and resource budget instead of reimplementing |
| [KServe](https://github.com/kserve/kserve/blob/master/README.md) | Standardized distributed inference, model serving and scaling; P10 | Apache-2.0 | Kubernetes, controllers/CRDs, serving runtimes; Knative for serverless features; optional ModelMesh | Network model service with mTLS/authorization, digest-pinned artifacts, request budgets; native API owns policy and provenance | P3: optional cluster profile only after local baseline and isolated rollout |
| [NVIDIA Triton](https://github.com/triton-inference-server/server/blob/main/README.md) | CPU/GPU inference, batching, ensembles and V2 inference APIs; P10 | BSD-3-Clause server; backend/image licenses separate | Native server/container, model repository and compatible backend (ONNX etc.); some GPU-specific images | Explicit model loading only; no untrusted Python backends or public model-control APIs; bound batches; compare actual CPU latency/throughput to ONNX | P3: evaluate optional CPU ONNX serving; defer if overhead outweighs benefit |
| [KEDA](https://github.com/kedacore/keda/blob/main/README.md) | Event-driven Kubernetes scaling; P10/P11 existing manifest | Apache-2.0 | Kubernetes controller, metrics server, CRDs, read-only Postgres query or Prometheus | Least-privilege scaler credentials, replica caps, no raw queue payload, no scale-to-zero until lease recovery proven | P1 maintain existing manifest; P3 live verification with disposable cluster |
| [Argo Rollouts](https://github.com/argoproj/argo-rollouts/blob/master/README.md) | Canary/blue-green with analysis and abort; P9/P10 | Apache-2.0 | Kubernetes controller/CRDs; optional traffic manager and Prometheus | Only approved digests; require signed provenance, valid metrics and human gates; missing metrics abort, no advisory bypass | P3: deploy optional rollout overlay after local deployment lifecycle exists |
| [Open Policy Agent](https://github.com/open-policy-agent/opa/blob/main/README.md) | Rego policy decisions and reusable policy bundles; P6/P13 | Apache-2.0 | Go binary/container or local server; no paid API | Trusted, pinned read-only bundles; disable external network and sensitive decision logging; fail to REVIEW/deny, never override authorization or native approval | P1/P2: isolated optional policy parity adapter; native engine remains default |
| [Cosign](https://github.com/sigstore/cosign/blob/main/README.md) | Image/blob signatures, attestations and verification; P13/P15 | Apache-2.0 | Go CLI/container; OCI registry for image signatures; optional keyless identity/transparency services | Verify expected identity/digest with pinned trust roots; protect keys, never sign failed gate; signatures do not imply model validity or security clearance | P1: optional offline local blob evidence signing/verification; P3 image attestation pipeline |

Priorities: P0 = stabilize/maintain existing work, P1 = first optional
CPU integrations, P2 = subsequent workflow/data adapters, P3 = separate
cluster deployment profiles. These are upstream integration priorities,
not the P0–P15 master specification phase numbers.

## Proposed boundaries

```mermaid
flowchart LR
  Input --> Native[Native bounded inference]
  Native --> Policy[Native policy and review]
  Policy --> Passport[Signed decision passport]
  Native --> Eval[Offline evaluation]
  Eval --> Fairlearn
  Eval --> MLflow
  Eval --> Evidently
  Eval --> Cleanlab
  Passport --> Sink[Optional minimized event/review bridge]
  Sink --> Osprey
  Sink --> Coop
  Policy -. advisory parity .-> OPA
  Passport -. evidence signing .-> Cosign
  Native -. optional cluster profile .-> Serving[KServe or Triton]
  KEDA -. worker scaling .-> Serving
  ArgoRollouts -. approved rollout .-> Serving
```

No external system is the authority for a moderation verdict, human approval,
tenant authorization or model promotion. Existing local API, queue, policy,
database and SDKs remain functional with all new profiles disabled. Each
integration gets a narrow interface, versioned config, bounded input/time/memory,
explicit errors, no raw content logging and optional dependency audit.

## Incremental implementation and migration

1. Fix existing comparison regression and run normal CI. Preserve the existing
   branch and baseline evidence.
2. Add Fairlearn offline group evaluation using actual library MetricFrame,
   validation-only thresholds, held-out supplied language labels, minimum
   support, aggregate results and a separately pinned dependency profile.
   Run synthetic unit/integration tests and a deterministic workload timing
   benchmark on CPU. Record actual environment and measurements, not claimed
   accuracy. Default evaluation and HTTP API must work without Fairlearn.
3. Implement a metrics-only MLflow local export; prove offline create/read
   run using a disposable local store. Add Evidently drift and Cleanlab
   suggestions on separate optional profiles with synthetic numeric tests.
4. Add IndicLID candidate route only after license, artifact format, digest,
   supported script mapping and Windows/CPU checks. Evaluate against Lingua;
   keep Hindi toxicity models separate and unvalidated.
5. Add OPA parity checks and Cosign evidence verification; existing authorization
   and signed decision records cannot be replaced by optional adapters.
6. Define Osprey/Coop interoperability against pinned API versions with a
   fake local receiver for contract tests and separately verified real services.
   Never import real user moderation records for testing.
7. Render separate KServe/Triton/KEDA/Argo overlays; test with disposable
   cluster, least privilege, bounded resources and staged rollout. Do not require
   any of these for local startup.

Per adapter: record exact release and licenses/NOTICE, transitive dependency
audit and SBOM, fail-closed/advisory semantics, unit/real-library integration
tests, reproducible synthetic workload, documented install/uninstall and
migration (including rollback), cross-platform CI, and actual evidence.
No schema migration without an upgrade/downgrade test. No production approval
or external data registration without separate review. Keep raw content and
model weights out of Git. Do not infer that upstream benchmarks are KavachAI
measurements.

## Status

Discovery completed for all 15 repositories; license identification is
preliminary, not redistribution clearance. Faster-whisper and KEDA were
already present. First new integration selected: Fairlearn. All other
proposed new adapters remain pending. No upstream repository was cloned.

First implementation: optional [Fairlearn adapter](fairlearn-integration.md) using MetricFrame in the offline evaluator; version 0.15.0 pinned, no base dependency or database migration. Unit tests, real-library tests, CPU benchmark and separate cross-platform CI/audit added. Actual integration verification and benchmarks pending CI.

Observed Fairlearn Linux and Windows integration tests, all nine dependency audits and measured numeric benchmarks are documented in [Fairlearn integration evidence](fairlearn-integration.md#observed-verification-at-6301d69). Other new upstream adapters are pending.

U2/U3 increment: [MLflow and Evidently offline adapters](upstream-mlops.md) implemented with separate optional dependencies and cross-platform CI. Native serving and approval unchanged; real-library verification pending. Live lifecycle and monitoring still pending.

U4: [IndicLID first-stage candidate adapter](indiclid-integration.md) implemented; real upstream artifacts and redistribution review remain pending. Existing Lingua is default. No unsafe BERT checkpoint loader or remote download. Linux synthetic runtime CI and dependency audit pending.

## Governance continuation

The [Cosign verifier and Release Trust Center](release-trust-center.md)
now support digest-pinned verification and inspection of scanner evidence.
The Linux amd64 verifier was independently authenticated. Local blob
and registry signature tests passed against upstream release fixtures.
A complete KavachAI signed attestation bundle remains pending.

The [CPU governance demonstration](governance-demo.md) runs native
identity controls, audit and review, and the separate ONNX shadow and
advisory rollout exercise. Representative data and artifact licensing
review remain necessary for pretrained IndicLID and Detoxify validation.
Osprey and Coop version-specific adapters and live KServe, Triton, KEDA
and Argo rollout verification remain open.
