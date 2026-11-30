# Durable decision delivery

Set `KAVACH_DECISION_IDEMPOTENCY_KEY` to a random secret of at least 32
characters to enable the `Idempotency-Key` header on
`POST /v1/decisions`. Use a new client-generated key for each logical
submission. The same key and request return the original passport and review
for 24 hours. Reusing the key for different inputs returns HTTP 409. The store
retains keyed digests of the request and key. Keep the service secret
consistent across instances for the lifetime of active keys.

To receive notifications, configure an operator-owned
`KAVACH_DECISION_WEBHOOK_URL` and a separate random
`KAVACH_DECISION_WEBHOOK_SECRET` of at least 32 characters. The service accepts
HTTPS endpoints and HTTP loopback for local tests. It inserts the delivery in
the same database transaction as the passport and review. A worker dispatches
events, retries transient HTTP and network failures up to five total attempts
and purges deliveries after 24 hours. Retries use the same event ID. Changing
the configured URL leaves previous deliveries bound to the original endpoint.

Receivers should validate `X-Kavach-Signature` using HMAC-SHA256 over the
UTF-8 timestamp, a period, the event ID, a period and the exact request body
bytes. The signature header is `sha256=` followed by the hex digest. Use
`X-Kavach-Timestamp` for freshness and `X-Kavach-Event` to suppress duplicate
processing. Notification bodies contain event, passport and review IDs and a
creation timestamp. Payloads exclude original moderation content.

The integration test uses a loopback HTTP receiver and a migrated database.
Two concurrent requests with the same idempotency key produced one passport,
one review and one notification. The receiver returned a transient error
and verified the signature and stable event ID on the retry.


## Governed outbox admission

When the Resource Governor is enabled, the per-tenant delivery lock
serializes admission against pending and retained webhook row limits.
A full outbox returns HTTP 429 with `webhook_capacity` or
`webhook_retention`. The passport, review and idempotency record roll
back with the denied delivery; no notification is silently dropped.
An already committed idempotent replay does not consume another slot.
Expired delivery records are removed before admission. Usage reports
include aggregate pending and retained delivery counts. This is a
row-count budget, not a database-file byte limit. Existing ungoverned
deployments retain their previous behavior.
