# KavachAI Python client

Install with `python -m pip install ./sdk` from a repository checkout.
Use `KavachClient(base_url, api_key)` as a context manager. It provides
text moderation, readiness and durable job submission, lookup, cancellation
and retry. HTTP errors are raised by HTTPX.

Run `kavachai-smoke --url http://127.0.0.1:8000` against a migrated local API
with its worker enabled. Set `KAVACH_CLIENT_API_KEY` if the service uses an
API key. This command exercises readiness, synchronous moderation and a
synthetic durable job, and reports the observed outcomes as JSON.
