# KavachAI

Local-first AI safety and moderation API. The current implementation focuses on text moderation; other modalities remain planned.

## Run the prototype

```bash
sh scripts/setup.sh
cd p0
.venv/bin/python -m uvicorn main:app
```

On Windows, run `powershell -File scripts/setup.ps1` from the repository root, then run `.venv/Scripts/python.exe -m uvicorn main:app` from `p0`.

Alternatively, from `p0` run `docker compose up --build`. API documentation: http://localhost:8000/docs.

```bash
curl -X POST http://localhost:8000/v1/moderate -H "Content-Type: application/json" -d '{"text":"Hello world"}'
```

Without a model, responses intentionally route to REVIEW.

## Local model inference

Install `p0/requirements-model.txt` in a separate virtual environment. Supply a compatible local Transformers sequence-classification model containing safetensors, tokenizer and configuration. Set `KAVACH_MODEL_PATH` to its directory. No runtime downloads or paid API are required. The adapter defaults to CPU. A matching CUDA-enabled PyTorch build is required for `KAVACH_MODEL_DEVICE=cuda`. Check your model license and labels.

Set `KAVACH_POLICY_PATH` to a JSON file following the schema in [the P1 guide](docs/text-moderation.md). Risk labels and thresholds must be chosen and validated for the exact model and target domain. A configured policy can preview thresholds and matches. Locally configured checkpoints stay in REVIEW until enforcement approval is implemented and model validation is available. Missing scores, bad configuration and inference errors also route to REVIEW.

## Endpoints

- GET /health and /live — liveness
- GET /ready — migrated database readiness and optional Redis diagnostics
- GET /v1/status — model and policy configuration
- POST /v1/moderate and /v1/classify — shared moderation pipeline
- POST /v1/moderate/batch — up to 16 ordered items
- POST /v1/jobs and GET /v1/jobs/{id} — submit and track persistent jobs
- POST /v1/jobs/{id}/cancel and /retry — cancel or requeue failed work
- GET /metrics/ — Prometheus decision counts and latency

Run tests from `p0` with `python -m pytest -q`. Unit tests use injected deterministic model outputs; they do not establish real-world classifier accuracy.

## Service configuration

SQLite stores the local service schema. Run `python -m alembic upgrade head`
from `p0` before starting Uvicorn. Compose runs this migration at startup.
For PostgreSQL and Redis, set a URL-safe local
`KAVACH_DB_PASSWORD` and run
`docker compose -f compose.yaml -f compose.postgres.yaml up --build`.
You can also supply `KAVACH_DATABASE_URL` and `KAVACH_REDIS_URL` directly.
Set `API_KEY` to require the `X-API-Key` header on versioned routes.
The validation error format now uses a generic 422 message to avoid echoing
submitted inputs. The service retains the existing moderation fields and status path.

Health checks and metrics are intended for a trusted local network. See the
[service guide](p0/README.md) for queue retention and Redis configuration. Grafana and Prometheus can be started with the observability overlay
documented in the service guide. See [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)
for verification evidence and pending phases.

## Local operations and integration demo

Open `http://localhost:8000/dashboard/` for service checks, the human review
queue and moderation job lookup. The dashboard calls the same-origin API
and keeps the optional API key in page memory.

Install the [Python SDK](sdk/README.md) with `python -m pip install ./sdk`.
Run `kavachai-smoke` against a running local service to exercise readiness,
text moderation and a durable job. See [the service guide](p0/README.md)
for optional dependencies and [the development plan](DEVELOPMENT_PLAN.md)
for model validation and release status.
