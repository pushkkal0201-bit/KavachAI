# KavachAI foundation

From this directory run `docker compose up --build`. Open http://localhost:8000/docs. Local prototype: model and validated policy are optional and must be supplied by the operator. Without them the service routes requests to REVIEW. See the root README and docs/text-moderation.md for configuration. Metrics: /metrics/. Run tests with `pip install -r requirements.txt` then `python -m pytest -q`.

## Observability

Set a local `GRAFANA_PASSWORD`, then run
`docker compose -f compose.yaml -f compose.observability.yaml up --build`.
The stack provisions the Prometheus data source and an API dashboard. The
local in-process demo benchmark is available via `python benchmark.py`.
It sends synthetic requests with the default no-model configuration.

## Redis cache and durable moderation jobs

Redis caching is opt-in. Configure `KAVACH_REDIS_URL`, a strong random
`KAVACH_CACHE_SECRET`, and `KAVACH_MODEL_VERSION` identifying the immutable
artifact revision, including model and tokenizer. Change the version when the
artifact or inference configuration changes. The policy is included in the key
automatically. `KAVACH_CACHE_TTL` defaults to 300 seconds. Cache entries contain
authenticated moderation results and keyed digests. Inputs flagged by built-in privacy checks,
background jobs, and failed inference bypass cache writes. Redis failure falls
back to local inference and is reported in readiness diagnostics.

Run `alembic upgrade head` before using the queue. Jobs are processed by one
worker per API process by default. Set `KAVACH_JOB_WORKER=false` for an
API-only process and run at least one worker-enabled process against the same
database. Set consistent queue settings on all processes. `KAVACH_JOB_CAPACITY`
defaults to 100 queued or running jobs and `KAVACH_JOB_ATTEMPTS` to 3 attempts per
retry cycle. A full queue returns HTTP 429. Workers retry transient failures
with bounded delays and recover interrupted work after a lease expires.
Cancellation takes effect on stored state immediately. Already running model
inference can finish in memory, and its result is discarded.

The queue temporarily stores the input in the configured database to survive
restarts. Successful and cancelled jobs clear the input. Failed jobs retain it
for manual retry while the job is still within `KAVACH_JOB_RETENTION` (default
3600 seconds from submission). A running worker periodically deletes expired
rows. Keep the database and backups restricted. Logical deletion does not
guarantee erasure from storage files or backups. The local API key protects the
job routes in the same way as the existing text routes and represents one shared
trust boundary.

The Redis integration tests require a disposable Redis instance with
`CLIENT PAUSE` available. Set `KAVACH_TEST_REDIS_URL` before running pytest
to verify cache hits, expiry, corruption fallback, timeout and recovery.

## LLM guardrails

`POST /v1/guardrails/check` accepts `text` and a `stage` of `input` or
`output`. The default local provider reports narrow heuristic signals for role
markers, instruction overrides and possible contact information. The response
omits the submitted text. All responses are advisory REVIEW, including empty
signal sets and provider errors. The provider contract accepts stage-scoped
signals from optional adapters. The local endpoint works on CPU without an
external model or API.

For structured output, set `KAVACH_GUARDRAIL_OUTPUT_SCHEMA_PATH` to a trusted
local JSON Schema Draft 2020-12 document up to 64 KiB, then restart the service.
Send the output string as `text` to `POST /v1/guardrails/check/structured`.
The response includes the existing output heuristics and a `schema_outcome` of
`valid`, `invalid_json`, `schema_mismatch` or `schema_unavailable`. Schema
references resolve locally within the document. Results omit submitted content
and detailed validation messages. The endpoint always returns advisory REVIEW
and leaves enforcement or regeneration to the caller.

## Media intake and contact redaction

`POST /v1/media/{image,audio,video}` accepts JSON with a base64 `data` field.
Limits are 4 MiB decoded and two concurrent intake operations per process.
The image route decodes PNG, JPEG and WebP, the audio route checks PCM WAV,
and the video route uses optional local `ffprobe` for MP4 and Matroska/WebM
stream dimensions. Video probing has a deadline and accepts only the request
bytes. The CPU container omits FFmpeg by default. Media responses remain
REVIEW and report structure or unavailable coverage. No media is persisted
by the intake routes.

`POST /v1/media/image/moderate` accepts the same PNG, JPEG and WebP request
format and limits as the image intake route. Install `requirements-model.txt`
with a CPU build of PyTorch and set `KAVACH_IMAGE_MODEL_PATH` to a local
Transformers image classifier snapshot. Optionally pin the single weights file
with `KAVACH_IMAGE_MODEL_SHA256`. The adapter uses the checkpoint's image
processor and class labels. The route shares the bounded inference executor
with text moderation. It returns advisory REVIEW with `classifier` coverage
only after successful scoring. Missing models, inference errors or exhausted
budgets return `unavailable` coverage and empty scores.

The CPU smoke test uses the Apache-2.0
[Falconsai image checkpoint](https://huggingface.co/Falconsai/nsfw_image_detection/tree/96cb0d0342c7afb80cab76ecc58b265fa44da256).
Place `config.json`, `preprocessor_config.json` and `model.safetensors` from
that revision in the configured directory. Set `KAVACH_IMAGE_MODEL_SHA256` to
`97b2ce64ec146884b37f98ee7944ca4891aa72f6827dc0cb10684a1cbecd5830` and run
`python image_smoke.py` from `p0`. This checks the real checkpoint on an
in-code landscape fixture. Representative accuracy and calibration remain open.

`POST /v1/media/image/analyze` and `/analyze/batch` extend the existing image
classifier with advisory OCR checks, descriptive metadata, perceptual
fingerprints and linked reviews. The batch accepts up to eight items within
the shared HTTP body limit. Install Tesseract and the required local language
data to enable OCR, and configure `KAVACH_IMAGE_OCR_LANGUAGE` (default `eng`).
The database retains analysis summaries available at
`GET /v1/media/image/observations/{id}`. Summaries omit original images,
raw OCR text and metadata values. The duplicate candidate uses Hamming
distance across the most recent 1,000 fingerprints (default distance 5,
configured by `KAVACH_IMAGE_DUPLICATE_DISTANCE`). Simple images can share a
fingerprint and resizing or cropping can change it. Duplicate candidates
remain advisory.

For durable speech transcription and timestamped moderation, see the
[local audio guide](../docs/audio-moderation.md). See the
[video guide](../docs/video-moderation.md) for durable frame, audio and
subtitle analysis.

`POST /v1/privacy/redact` accepts `text` and returns text with matching
email and phone patterns replaced, along with replacement counts. This route
does not persist the request. Other kinds of personal data can remain in the
returned text.

## Review policy replay and operational metrics

`POST /v1/policies` creates an immutable review-priority version from
`weights` and `escalation_threshold`. Activate any version with
`PUT /v1/policies/{id}/activate` to roll forward or back. Send the
guardrail signal category names as `signals` to `POST /v1/risk/assess`.
Include a `policy_id` to replay an earlier assessment. The response
contains the policy ID and weighted contributions for each distinct signal.
The two possible priorities are standard and escalated. Both remain REVIEW.

The Prometheus endpoint exposes cache hits, misses and failures, queue
admissions and database failures, and executor saturation and deadline counts.
Metric labels come from finite operational enums and omit submitted content.

## Model registry

Set separate random `KAVACH_OPERATOR_KEY` and `KAVACH_AUDIT_KEY` values to
enable `/v1/models`. Pass the operator key as `X-Operator-Key` and the
existing API key if configured. Register a manifest with the SHA-256,
HTTPS source, immutable revision, declared license and checkpoint format.
`PUT /v1/models/{digest}/retire` records retirement. The audit endpoint
checks signatures generated by the service before returning lifecycle events.
The signing key must be retained to verify events. These signatures detect
changes to existing event contents. They do not establish event-log
completeness or individual reviewer identity.

`python artifacts.py FILE SHA256` verifies a local file against a known
digest. Verify tokenizer files and any ONNX external weights separately.
Registry metadata records operator-supplied provenance and does not load,
promote or approve a model.
