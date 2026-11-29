# Multimodal decision passports

After migrating the database, submit one or more sources to
`POST /v1/decisions`.

| Field | Input |
| --- | --- |
| `text` | Text to run through the local classifier and contact heuristics |
| `image` | Object with the base64 `data` field used by the image route |
| `audio_job_id` | Identifier for a durable audio job |
| `video_job_id` | Identifier for a durable video job |
| `guardrail` | Object with `text` and `stage` |
| `privacy_text` | Text to inspect with contact heuristics |
| `policy_id` | Optional immutable review-priority policy version. Defaults to the active version |
| `aggregation` | Optional positive weights by source and a disagreement gap |

The passport reports the coverage and known artifact versions for each requested
source. Sources with missing, expired or unfinished jobs are marked unavailable.
It maps recognized labels to shared categories and computes a weighted mean
over sources that supply each category. Unmapped labels contribute no category
score. Source gaps at or above the configured threshold are flagged. These
diagnostics are model scores with unknown calibration. The review-priority
policy evaluates known heuristic signals separately. The service creates a
REVIEW decision and links it to a human review in one transaction.

Fetch recent passports with `GET /v1/decisions` or an individual record
with `GET /v1/decisions/{id}`. `POST /v1/decisions/{id}/replay` recomputes
the assessment from the stored evidence and immutable policy snapshot. Replay
works after a policy change or media-job expiry. Passports retain versioned
scores, opaque references and signal categories. Raw input, transcripts and
recognized contact values remain outside the passport.

A Linux CPU smoke test ran the pinned FalconSai image classifier, Whisper Tiny
and Toxic-BERT through the video endpoint and decision API. The five-second
synthetic video completed in 5.621 seconds and returned five image samples,
six transcript text scores and six subtitle text scores. An ensuing decision
returned seven normalized categories with linked review and exact assessment
replay. This verifies integration on synthetic input. Model calibration,
enforcement approval, passport signing and tenant isolation remain pending.

## Ed25519 signing and rotation

Install `p0/requirements-signing.txt` and configure
`KAVACH_DECISION_SIGNING_KEY_PATH` with a protected Ed25519 PKCS#8 PEM
private key. New passports then include a signature and a key identifier
derived from the public key. `GET /v1/decisions/{id}/verify` checks the
signature against the persisted passport and returns `verified`, `invalid`,
`unsigned` or `unknown_key`.

For rotation, archive the prior public key as a PEM file in the trusted
`KAVACH_DECISION_VERIFICATION_KEYS_PATH` directory. Point the service to the
new private key and restart. Retain old public keys to verify historical
records. A verification-only instance can configure just the public directory.
Configuration errors in the optional keyring prevent startup. Keep private
keys outside the repository and restrict access to the signing process.

Signatures cover the sorted, compact ASCII JSON form of the persisted record
with the `signature` property excluded. Tests cover signing, restart with a
new key, historical verification and modification detection. Signatures
verify individual records. Detecting deleted records or a removed signature
requires an independent ledger or signed external copy.

## Safety Graph

Open a saved decision in Decision Explorer to expand its Safety Graph. The
read-only `GET /v1/decisions/{id}/graph` endpoint returns versioned nodes
and edges for recorded evidence, model references, categories, weighted
contributions, policy snapshots, request actors and linked reviews.
Contribution scores keep the passport's original scale. The response
contains no submitted text or media bytes.

The graph reports the signature verification status and rejects an invalid
record with HTTP 409. A node marked `linked_record` contains information
from a related database record. Existing role permissions control access
to review status and policy approval details. Review status reflects the
linked review when queried. A policy approval appears only if its timestamp
predates the decision. Deployment versions and reviewer attribution require
additional persisted provenance before the graph can display them.

New review resolutions persist a linked outcome with a timestamp, optional
`reason_code`, the original decision and policy version where available,
and the authorization profile. Named tenant credentials also record the
reviewer's principal, role and tenant. Reviewers and auditors with review
read permission can inspect `GET /v1/reviews/{id}/events` and view the linked
outcome and reviewer in the Safety Graph. Legacy or local credentials
cannot establish a named reviewer. Existing resolutions remain readable
without adding inferred attribution. The outcome is a separate persisted
event and leaves the passport signature unchanged.

A new passport with verified text inference from a configured Guardian
champion can also include the signed `text_deployment` reference. It captures
the revision observed when the passport is saved, model digests, approval
and evaluation identifiers, and the runtime. The `champion_only` assignment
records that the Decision Passport endpoint used the primary classifier.
Advisory candidate samples from the text moderation endpoint never affect
passport scores. The Safety Graph reads the stored reference, so later
rollout changes cannot rewrite the earlier graph or its assessment replay.
