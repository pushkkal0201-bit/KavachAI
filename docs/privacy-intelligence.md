# Local privacy intelligence

`POST /v1/privacy/inspect` accepts up to 4,096 characters of `text`.
Optional fields are `categories`, `mode`, `mask_character`, and
`retain_summary`. Responses include transformed text, entity categories,
confidence indicators and half-open Unicode code-point offsets into the
original input. The original contact redaction route remains available.

Built-in categories include email, phone, IPv4 and IPv6, Luhn-checked payment
cards, IBAN for supported countries, labeled personal names, address
candidates and labeled credentials. Confidence describes detector output.
These detectors can miss context-dependent names, addresses and credentials.

Redaction replaces values with category labels. Masking replaces each
detected character and preserves character offsets. Pseudonymization uses
category-scoped HMAC and requires a random `KAVACH_PRIVACY_PSEUDONYM_KEY` of
at least 32 characters. Identical exact matches in a category produce the same
pseudonym under the same key. Pseudonyms can link records and should be treated
as personal data.

To add named-entity recognition, install `p0/requirements-privacy.txt` and set
`KAVACH_PRIVACY_NER_PATH` to a trusted, licensed local spaCy pipeline directory.
Choose `KAVACH_PRIVACY_NER_PROVIDER=spacy` or `presidio` and set the language
with `KAVACH_PRIVACY_NER_LANGUAGE`. Both adapters use the local pipeline for
person entities and return explicit coverage. Core processing needs neither
package.

Summary storage is opt-in. Summaries contain counts, coverage and expiry.
Retrieve a summary at `GET /v1/privacy/reports/{id}` and delete it with
`DELETE` at the same path. Reports expire after `KAVACH_PRIVACY_RETENTION`
seconds (3,600 by default). A worker process purges expired rows once a minute.
Database backups follow their own retention schedule. The inspection API and
stored reports use the service's existing shared API-key trust boundary.

Integration tests exercised both spaCy and Presidio with a locally generated
synthetic entity-ruler pipeline, and verified the built-in offsets, checksum
validation, masking, pseudonyms, expiration and deletion. Precision and recall
on representative personal-data samples remain unmeasured.

`GET /v1/privacy/reports?limit=25&cursor=<previous-next-cursor>` returns unexpired minimized summaries in opaque ID order, plus configured retention seconds. The cursor is optional; list permissions match report reads. Retention remains operator-configured. The existing delete endpoint removes an identified summary.
