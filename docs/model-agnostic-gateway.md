# Model-agnostic gateway — experimental text-only adapter

KavachAI provides a limited subset of the OpenAI Chat Completions API at POST /v1/chat/completions. It screens every input message and the returned assistant text with the existing local classifier. It does not modify model weights, train a classifier, guarantee safety, or implement prompt-injection defense.

## Modes and safety boundaries

- Enforce (default): only an explicitly calibrated ALLOW can pass. The current classifier returns REVIEW, so input is withheld (HTTP 409), and no provider request is made.
- Observe: explicit developer opt-in for trusted local experiments with synthetic data. Valid uncalibrated scores can be forwarded; headers report REVIEW. This mode can return unsafe content and is not a safety control. Missing model, inference failure, invalid scores, and blocked decisions still withhold content. Output is fully buffered before screening.
- Supports one configured model, non-streaming plain text, one output choice, up to 16 messages and 8192 input characters total. No tools, multimodal content, arbitrary upstream URLs, or provider-specific options. The underlying classifier truncates at 512 tokens per input; long/contextual attacks are not comprehensively screened.
- Fixed upstream destination, separate upstream and gateway credentials, no redirects, bounded output bytes, network timeout, and sanitized upstream errors. This is a local prototype, not a public multi-tenant gateway; the existing moderation/metrics endpoints are unauthenticated. No body-level request limit or production load protection is claimed.

## Configuration

Set environment variables in the process running p0/main.py, keeping keys outside Git:

| Variable | Example / purpose |
|---|---|
| KAVACH_MODEL_PATH | Trusted local multilabel safetensors model directory (see text baseline) |
| KAVACH_UPSTREAM_URL | http://127.0.0.1:11434/v1/chat/completions (host-local Ollama example) |
| KAVACH_UPSTREAM_MODEL | Exact configured model name |
| KAVACH_GATEWAY_KEY | Random secret for this gateway |
| KAVACH_UPSTREAM_KEY | Optional separate provider secret |
| KAVACH_GATEWAY_MODE | enforce (default), or observe for synthetic local tests |

Only HTTPS or loopback HTTP is accepted. Do not expose the application publicly. If the upstream runs inside a container, configure appropriate network connectivity; the loopback example assumes both processes run on the same host. Install the optional local model dependencies as described in [text baseline](text-inference-baseline.md). Start from p0 with uvicorn main:app --host 127.0.0.1 --port 8000.

A chat request uses the configured model, messages, stream=false, and optional max_tokens (1–512). Authenticate with Authorization: Bearer followed by your gateway key. A successful response contains a minimal chat completion object plus X-Kavach-Mode, X-Kavach-Input-Decision and X-Kavach-Output-Decision headers. HTTP 409 means review required; 403 means blocked; 502 means unsupported/unavailable upstream; 503 means configuration missing. The adapter is not a drop-in replacement for the entire OpenAI API.

## Verification

Run python -m pytest -q from p0. Offline tests exercise FastAPI routes with injected classifier scores and HTTPX MockTransport; no live LLM compatibility or actual model accuracy is established. Next: independent held-out evaluation, calibration with separate data, long-input handling, API hardening and real provider smoke tests before an enforcement release.

Protocol reference: https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
HTTP client reference: https://github.com/encode/httpx/blob/0.28.1/docs/quickstart.md
