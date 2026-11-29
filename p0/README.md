# KavachAI foundation

From this directory run `docker compose up --build`. Open http://localhost:8000/docs. Local prototype: model and validated policy are optional and must be supplied by the operator. Without them the service routes requests to REVIEW. See the root README and docs/text-moderation.md for configuration. Metrics: /metrics/. Run tests with `pip install -r requirements.txt` then `python -m pytest -q`.

## Observability

Set a local `GRAFANA_PASSWORD`, then run
`docker compose -f compose.yaml -f compose.observability.yaml up --build`.
The stack provisions the Prometheus data source and an API dashboard. The
local in-process demo benchmark is available via `python benchmark.py`.
It sends synthetic requests with the default no-model configuration.
