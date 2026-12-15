# KavachAI

Multimodal content moderation and guardrail API (text-first development prototype).

## Quick start

From p0, run `docker compose up --build`. API docs: http://localhost:8000/docs. The default container has no trained model. Do not expose this unauthenticated local prototype publicly.

Both `POST /v1/moderate` and `POST /v1/classify` expose uncalibrated multilabel scores if a trusted local model is configured. They deliberately return REVIEW in every case. See [text inference baseline](docs/text-inference-baseline.md) for optional model setup, the initial Colab benchmark, and limitations.

Run foundation tests from p0 using `python -m pytest -q`. The optional adapter test requires PyTorch. Image and audio inference, independent accuracy evaluation, calibration and production readiness are not established.
