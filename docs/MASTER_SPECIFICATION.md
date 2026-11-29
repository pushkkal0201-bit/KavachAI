# KavachAI — Comprehensive Development Continuation

Continue development of KavachAI from branch `codex/kavachai-development`, starting from commit `49391ae` or its latest verified descendant.

Repository: https://github.com/pushkkal0201-bit/KavachAI

The current implementation has 47 reported passing local tests and six successful GitHub Actions jobs.

Preserve all existing functionality. Do not restart the repository.

## 1. Permanent development specification

Create `docs/MASTER_SPECIFICATION.md` containing this complete specification.

Update AGENTS.md to instruct future coding sessions to read:

- docs/MASTER_SPECIFICATION.md
- DEVELOPMENT_PLAN.md
- README.md
- Existing architecture and security documentation

Maintain persistent development continuity across sessions.

Audit the latest implementation and identify the exact gap between existing functionality and the following requirements.

# P0 — Foundation stabilization

P0 is already implemented. Avoid unnecessary rewrites.

Verify and improve:

- Redis caching correctness.
- Persistent queue reliability.
- Job lease recovery.
- Concurrent admission.
- Cancellation semantics.
- PostgreSQL and SQLite compatibility.
- Database migration reliability.
- Configuration validation.
- Windows and Linux compatibility.

Run regression tests after subsequent development.

# P1 — Complete text intelligence

Extend existing toxic-bert inference and model adapters.

Implement:

- Real multilingual model routing.
- Hindi and English support where validated models are available.
- Context-aware moderation.
- Spam and harassment classification.
- Category-specific risk thresholds.
- Model confidence and uncertainty handling.
- Batch inference.
- Model disagreement handling.
- Persistent human review.
- Explainable category-level moderation results.
- Actual ONNX checkpoint parity testing.
- Model artifact integrity verification.
- CPU inference optimization.

Develop a reproducible dataset acquisition and evaluation workflow using appropriately licensed data with suitable content-handling safeguards.

Use benign synthetic fixtures for routine development and CI.

Do not activate automated enforcement using unvalidated models.

# P2 — Advanced LLM guardrails

Expand the existing heuristic provider into a configurable defensive safety pipeline.

Implement:

- Input and output moderation.
- Prompt injection risk detection.
- Instruction-boundary isolation.
- Sensitive-data leakage prevention.
- JSON schema validation.
- Structured output enforcement.
- Topic restrictions.
- RAG citation consistency checks.
- Groundedness assessment.
- Tool-call permission validation.
- Human approval workflows.
- Untrusted content isolation.
- Guardrail policy composition.
- Guardrail event provenance.

Provide optional integrations for Ollama, Hugging Face, OpenAI-compatible providers, LangChain and LangGraph.

Evaluate appropriately licensed local guardrail models.

Use harmless synthetic fixtures and authorized defensive testing. Do not include operational attack payloads or bypass instructions.

# P3 — Real image moderation

The existing media intake checks are insufficient.

Implement:

- Local pretrained image classifier integration.
- Image preprocessing.
- Model-specific label normalization.
- OCR integration.
- OCR text moderation.
- Perceptual hashing.
- Image metadata inspection.
- Batch image processing.
- Image confidence and uncertainty assessment.
- Model availability checks.
- Human review routing.

Evaluate suitable Transformers, CLIP-compatible and ONNX models.

Use Pillow, OpenCV and optional OCR dependencies.

Verify real inference with appropriately licensed, non-graphic examples.

Do not silently substitute metadata validation for image classification.

# P4 — Audio and video intelligence

Implement actual multimedia analysis.

Audio:

- Optional faster-whisper integration.
- Local speech recognition.
- Audio segmentation.
- Timestamped transcripts.
- Transcript moderation.
- Background inference jobs.
- Audio processing limits.

Video:

- Bounded FFmpeg-based processing.
- Configurable frame sampling.
- Frame classification.
- Audio transcription.
- Subtitle analysis.
- Timestamped moderation findings.
- Cross-modal risk aggregation.
- Timeline-based review.

Use safe synthetic media fixtures.

Implement strict resource limits, temporary-file cleanup, cancellation and timeouts.

# P5 — Privacy intelligence

Expand existing email and phone redaction.

Implement:

- Microsoft Presidio integration where compatible.
- spaCy-based named entity recognition.
- Personal name detection.
- Address candidate detection.
- Financial identifier pattern validation.
- IP address detection.
- Credential and secret pattern detection.
- Configurable masking.
- Redaction.
- Pseudonymization.
- Entity offsets and confidence.
- Document privacy reports.
- Data retention controls.

Use synthetic identifiers and dummy credentials in testing.

Never expose detected secrets in logs or analytics.

# P6 — Enterprise policy engine

Extend existing versioning and rollback.

Implement:

- Tenant-specific policies.
- Application-specific policies.
- Category-specific rules.
- Rule priorities and inheritance.
- Policy composition.
- Conflict detection.
- Policy simulation.
- Policy comparison.
- Approval workflows.
- Policy activation and rollback.
- Immutable historical versions.
- Deterministic decision replay.

Support ALLOW, REVIEW, BLOCK and REDACT.

Every decision must identify the policy version, model version, matched rules, uncertainty and explanation.

# P7 — Multimodal risk intelligence

Build a unified decision orchestration engine.

Implement:

- Cross-modal signal aggregation.
- Category-level risk assessment.
- Configurable signal weighting.
- Model disagreement detection.
- Uncertainty-aware decisions.
- Missing-signal handling.
- Context-sensitive policy application.
- Risk contribution explanations.
- Decision provenance graphs.
- Historical replay.
- Decision comparison.
- Moderation decision passports.

Do not misrepresent weighted risk scores as calibrated probabilities.

# P8 — Evaluation and benchmarking

Extend the existing offline evaluation framework.

Implement:

- Dataset registry.
- Dataset provenance and licensing.
- Model artifact registry.
- Reproducible dataset splits.
- Precision, recall and F1.
- AUROC and AUPRC where appropriate.
- Confusion matrices.
- Brier score.
- Calibration curves.
- Threshold optimization on validation data.
- Held-out test reporting.
- Multilingual performance evaluation.
- Fairness and subgroup analysis where data supports it.
- Model comparison.
- Regression detection.
- Latency and throughput benchmarks.
- CPU and memory measurements.

Generate real JSON, CSV, HTML and Markdown reports.

Separate synthetic engineering verification from representative model validation.

# P9 — MLOps and lifecycle governance

Extend existing model registration and signed lifecycle events.

Implement:

- Model cards.
- Artifact integrity checks.
- Model version management.
- Approval gates.
- Deployment history.
- Champion-challenger comparisons.
- Shadow deployment.
- Canary deployment.
- Rollback.
- Drift monitoring.
- Calibration monitoring.
- Performance regression alerts.

Evaluate optional MLflow integration.

Never promote a model without the necessary evaluation and approval evidence.

# P10 — Inference infrastructure

Improve existing bounded execution and persistent job queues.

Implement:

- Dynamic batching where supported.
- CPU worker pools.
- Optional GPU workers.
- Resource-aware scheduling.
- Backpressure.
- Request prioritization.
- Circuit breakers.
- Model caching.
- Model warmup.
- Admission control.
- Graceful degradation.
- Worker recovery.
- Configurable resource budgets.

Provide lightweight local and scalable deployment profiles.

Evaluate ONNX Runtime, Triton and vLLM only where technically compatible.

Complete Kubernetes deployment manifests and optional KEDA autoscaling.

If GPU or Kubernetes infrastructure is unavailable, keep these features explicitly unverified rather than fabricating deployment results.

# P11 — Observability and reliability

Implement complete operational monitoring.

Use Prometheus, Grafana and optional OpenTelemetry.

Track:

- Request count.
- Decision distribution.
- Model availability.
- P50, P95 and P99 latency.
- Inference errors.
- Queue depth.
- Worker health.
- CPU and memory utilization.
- GPU utilization when available.
- Cache effectiveness.
- Human review backlog.
- Model failures.

Provision Grafana dashboards automatically.

Implement alert rules, service-level objectives, backup and restoration procedures, and controlled local reliability tests.

Use only actual measured telemetry.

# P12 — Complete enterprise frontend

Replace or extend the basic operations dashboard into a professional application.

Use Next.js, TypeScript, Tailwind CSS and shadcn/ui if compatible with the existing architecture.

Create the following fully connected pages:

1. Overview
2. Moderation activity
3. Text playground
4. Image playground
5. Audio playground
6. Video playground
7. LLM guardrails studio
8. Privacy studio
9. Human review queue
10. Decision explorer
11. Decision provenance graph
12. Policy studio
13. Policy simulation
14. Model registry
15. Evaluation laboratory
16. Benchmark comparison
17. Deployment management
18. System observability
19. Audit timeline
20. Developer integrations
21. Tenant administration
22. Settings

Design a clean enterprise AI infrastructure interface with accessible navigation, responsive layouts, light and dark themes, meaningful data visualizations and complete loading, empty and error states.

All displayed statistics must come from real backend APIs.

Do not fabricate model outputs, activity logs or benchmark charts.

Resolve the current browser preview blocker using local Playwright headless tests or a GitHub Actions browser-testing job. Browser preview relay availability must not be required for automated frontend verification.

Capture screenshots only after successful browser tests.

# P13 — Enterprise security and governance

Extend existing API authentication and signed lifecycle events.

Implement:

- User identity management.
- Role-based access control.
- Tenant isolation.
- API key lifecycle management.
- Secure session management.
- Rate limiting.
- Audit trails.
- Tamper-evident audit records.
- Ed25519 decision signatures.
- Signature verification.
- Key rotation.
- Approval workflows.
- Secure configuration.
- Data minimization.
- Retention and deletion.
- Secure HTTP headers.
- Restricted CORS.

Define Administrator, ML Engineer, Reviewer, Developer, Policy Manager and Auditor roles.

Test tenant isolation and authorization using synthetic accounts in an isolated development environment.

Document the security threat model, trust boundaries, assumptions and known limitations.

# P14 — Developer ecosystem

Extend the existing Python SDK.

Implement:

- TypeScript SDK.
- Typed API clients.
- Synchronous moderation.
- Batch moderation.
- Asynchronous processing.
- Job cancellation and status.
- Signed webhooks.
- Webhook retries.
- Idempotency.
- LangChain integration.
- LangGraph integration.
- OpenAPI documentation.
- Developer examples.
- Error handling and retry policies.

Create an end-to-end demonstration application using benign synthetic content.

# P15 — Release engineering

Implement and verify:

- Unit tests.
- Integration tests.
- Browser tests.
- API contract tests.
- Database migration tests.
- Model inference tests.
- Authorization tests.
- Tenant isolation tests.
- Reliability and recovery tests.
- Load testing with safe synthetic inputs.
- Static analysis.
- Dependency vulnerability scanning.
- Container scanning.
- Software bill of materials.
- Reproducible builds.
- Cross-platform CI.

Prepare professional documentation:

- README.
- Architecture diagrams.
- Installation guide.
- API reference.
- Model configuration guide.
- Evaluation methodology.
- Hardware requirements.
- Deployment guide.
- Security documentation.
- Troubleshooting.
- Model cards.
- Benchmark reports.
- Known limitations.
- Third-party licenses.
- Release notes.

# Hardware and dependency constraints

- No mandatory paid APIs.
- CPU-only operation must remain supported.
- GPU acceleration must be optional.
- Support Windows and Linux.
- Use optional dependency groups for large ML packages.
- Avoid automatically downloading multiple large models.
- Allow configurable model and dependency cache directories.
- Support development on D: drive to avoid exhausting the Windows system drive.
- Prefer practical infrastructure over unnecessary complexity.

# Execution priority

Prioritize a complete demonstrable vertical slice:

1. Real text inference.
2. Local LLM guardrails.
3. Real image inference.
4. Audio transcription and moderation.
5. Privacy redaction.
6. Unified policy decisions.
7. Persistent decision provenance.
8. Human review workflow.
9. Backend-connected frontend.
10. Reproducible evaluation.
11. Enterprise infrastructure and release verification.

Develop other independent modules concurrently where appropriate.

# Completion rules

Do not stop merely because external representative data, GPU hardware or a browser preview relay is unavailable.

For every phase, independently track:

- Implementation status.
- Integration verification.
- Model validation.
- Production release approval.

Never report incomplete or unverified features as completed.

No mocked model may be presented as real inference. No synthetic test result may be presented as real-world accuracy.

Run regression tests after every substantial change.

Commit and push incremental verified changes to `codex/kavachai-development`.

Keep main untouched. Do not force-push or merge unverified changes.

Maintain DEVELOPMENT_PLAN.md and the permanent master specification throughout development.

Begin immediately by persisting this specification, auditing current gaps and implementing the highest-priority unfinished vertical slice.

Do not return only a plan. Execute the development work.