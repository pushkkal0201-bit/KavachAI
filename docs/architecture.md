# KavachAI: architecture

Multimodal moderation and policy enforcement.

Proposed design (not yet verified as implemented):

```mermaid
flowchart TD
Input --> Classifiers --> Policy --> Decision
```

## Demonstration

Synthetic benign inputs and review routing. Run only in an isolated local test environment.

## Release criteria

- One-command Docker Compose setup with no mandatory paid API.
- Automated unit and integration tests and CI.
- Prometheus metrics and provisioned Grafana dashboards.
- Reproducible demonstration with captured real telemetry.
- Document measured latency, limitations, and hardware requirements; label simulations separately.
- README architecture, quick start, security boundaries and API examples.
- Never commit credentials or fabricate benchmark results.

## Implemented runtime

The [service guide](../p0/README.md) documents the CPU runtime, API example, observability stack, and deployment.

Text-classification remains advisory. No validated calibration or multimodal models are supplied. The optional CPU Transformers adapter requires a locally prepared safetensors model and operator-installed Transformers and PyTorch.
