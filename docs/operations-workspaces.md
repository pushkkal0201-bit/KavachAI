# Activity, audit and developer workspaces

**Moderation activity** projects saved Decision Passports through
`GET /v1/activity`. Filter by `modality`, `decision`, `policy_id`,
`decision_id`, `start` or `end`. Timestamps are Unix seconds. The
dashboard interprets date filters in the browser's local time zone.
Use the returned `next_cursor` as `before` with the same filters.
Rows contain identifiers, modalities, outcomes and verification status.
Raw text and media are excluded. The Passport link opens existing
provenance and replay. Standalone moderation calls only appear if
represented by a saved Decision Passport.

**Audit timeline** uses `GET /v1/audit-timeline` with the same time and
cursor parameters and an optional `kind` filter. Named administrators
and auditors can read persisted artifact, lifecycle, deployment, policy
version, policy approval and named review events. Integrity reports
whether an event's signature verified, its key was unavailable, the
signature was invalid, or the event was unsigned. Actor and tenant
fields remain unavailable when historical records lack them. Both
workspaces export the authorized displayed page as JSON.

**Developer integrations** uses `GET /v1/integrations` to display
configuration and retained webhook delivery status. Named developers
can inspect availability. Named auditors and administrators can also
read delivery status, attempt counts and retry scheduling. The API
excludes destinations, credentials and payloads. The operator configures
the destination and signing key as service settings. Use the existing
[delivery guide](decision-delivery.md) for signature verification and
idempotent delivery. The dashboard links to OpenAPI and both SDKs.

These endpoints reuse existing tables and add no migrations.

The standalone **Safety graph** workspace loads a Passport identifier
through the existing authorized graph endpoint. Expand evidence and review
nodes with Enter or Space. Export writes the exact returned graph as JSON.
The embedded graph and Passport replay remain available in Decision
provenance.
