# Enterprise guardrail events

Send a `stage` and `text` to `POST /v1/guardrails/events`. Optional
`untrusted_context` entries are scanned as inert documents. Optional
`citation_sources` maps source IDs to excerpts and `citation_quotes` declares
quotes to compare against those excerpts. The report flags malformed and
unknown `[cite:ID]` references and exact quote mismatches. It does not evaluate
whether a cited source supports a claim.

Configure input and output schemas with `KAVACH_GUARDRAIL_INPUT_SCHEMA_PATH`
and `KAVACH_GUARDRAIL_OUTPUT_SCHEMA_PATH`. Schema references resolve locally.
A configured but invalid or missing schema denies tool authorization.
Configure `KAVACH_GUARDRAIL_POLICY_PATH` with an operator-owned JSON file
containing a `layers` array. Each layer has a `name` and may define
`blocked_topics`, `allowed_tools`, `require_approval` and
`sensitive_categories`. Topic and approval rules accumulate. A tool must be
allowed by each applicable allowlist. Output leakage checks apply the
configured category union, defaulting to all built-in detectors. A configured
tool call remains a permission candidate until checks pass.

Submit a `tool` with `name` and bounded JSON `arguments` to check its
permission. Guardrails never execute a tool. An approval-required candidate
creates a pending event when an audit key is configured. An operator can
approve or deny it with `POST /v1/guardrails/events/{id}/approval`, using the
same operator and audit configuration as the model registry. Resubmit the
same request with `tool.approval_id` to consume an approved grant. The grant
expires five minutes after the original event and binds the exact inputs,
arguments and policy version. Only one matching request can consume it.
Events store counts, signal categories, version and state rather than raw text
or arguments. Fetch events with `GET /v1/guardrails/events/{id}`.

The optional Python integrations in `p0/guardrail_adapters.py` include
loopback Ollama structured responses and label mapping for a configured local
Hugging Face classifier. Install `requirements-guardrails.txt` for the
LangChain runnable and LangGraph node. Their outputs remain advisory.
Loopback transport and role separation passed a mocked HTTP contract test.
The Ollama adapter still needs a live model integration test and performance
validation on representative inputs.
