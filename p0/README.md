# KavachAI foundation

From this directory run `docker compose up --build`. Open http://localhost:8000/docs. Local prototype: model and validated policy are optional and must be supplied by the operator. Without them the service routes requests to REVIEW. See the root README and docs/text-moderation.md for configuration. Metrics: /metrics/. Run tests with `pip install -r requirements.txt` then `python -m pytest -q`.
