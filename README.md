# KavachAI

Multimodal content moderation and guardrail API.

## Quick start

Copy `.env.example` to `.env`, set a strong API key, then run `docker compose up --build`. API docs: http://localhost:8000/docs.

This foundation does not contain trained models. Moderation requests return REVIEW until inference is configured. Do not use as a production safety gateway yet.
