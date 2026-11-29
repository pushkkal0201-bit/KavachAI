# KavachAI

Local-first AI safety and moderation API. The current implementation focuses on text moderation; other modalities remain planned.

## Run the prototype

```bash
cd p0
pip install -r requirements.txt
python -m uvicorn main:app
```

Alternatively, from `p0` run `docker compose up --build`. API documentation: http://localhost:8000/docs.

```bash
curl -X POST http://localhost:8000/v1/moderate -H "Content-Type: application/json" -d '{"text":"Hello world"}'
```

Without a model, responses intentionally route to REVIEW.

## Local model inference

Install `p0/requirements-model.txt` in a separate virtual environment. Supply a compatible local Transformers sequence-classification model containing safetensors, tokenizer and configuration. Set `KAVACH_MODEL_PATH` to its directory. No runtime downloads or paid API are required. The adapter executes on CPU. Check your model license and labels.

Set `KAVACH_POLICY_PATH` to a JSON file following the schema in [the P1 guide](docs/text-moderation.md). Risk labels and thresholds must be chosen and validated for the exact model and target domain. A configured policy is an operator assertion, not proof of calibration. Missing scores, bad configuration and inference errors route to REVIEW. Without calibrated policy configuration even real inference routes to REVIEW.

## Endpoints

- GET /health — liveness
- GET /v1/status — model and policy configuration
- POST /v1/moderate and /v1/classify — shared moderation pipeline
- GET /metrics/ — Prometheus decision counts and latency

Run tests from `p0` with `python -m pytest -q`. Unit tests use injected deterministic model outputs; they do not establish real-world classifier accuracy.

## Boundaries

Local prototype, not a production safety gateway. Authentication, request limits, model calibration, multilingual evaluation, robust PII detection, multimodal inference, and operational controls are not complete. Keep it on a trusted local network; do not expose it to untrusted traffic. No model benchmark is claimed.
