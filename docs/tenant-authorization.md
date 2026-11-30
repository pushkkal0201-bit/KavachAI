# Role-based access and isolated tenant deployments

Use a separate service deployment and database for each tenant. Enable
role-based access with `KAVACH_ROLE_KEYFILE`, pointing to a protected,
operator-owned local JSON file. Supply the same file to the API and worker
and keep database credentials and backups separate. A role-enabled startup
binds the database to the file's tenant identifier and rejects another
tenant's file. An accessible bound database also rejects legacy startup
without role credentials.

The file has a `tenant` identifier and a `credentials` array. Each credential
contains `principal`, `role`, and the lowercase SHA-256 of a high-entropy API
key. Generate keys with a cryptographically secure random generator and
distribute the original key separately. Optional `expires_at` uses Unix
epoch seconds. Rotate or revoke a key by replacing the credential file
and restarting the service. Clients send the original key as
`X-API-Key`. In role mode the shared legacy `API_KEY` is ignored.

| Role | Access |
| --- | --- |
| `administrator` | All versioned routes |
| `ml_engineer` | Model registry, evaluations and operational data |
| `reviewer` | Review resolution, read-only media and policy, and decision replay |
| `developer` | Moderation, jobs, guardrails, privacy and decisions |
| `policy_manager` | Policy creation, simulation, comparison and activation |
| `auditor` | Read-only provenance, review, policy, model, evaluation and operations data |

Model registry operations and operator approvals also require
`X-Operator-Key` and the service's configured operator and audit keys.
`GET /v1/auth/whoami` returns the caller's principal, role and tenant.
New decision passports include that actor, and decision idempotency keys
are scoped to the actor. Keep health and metrics on an internal network.

Set `KAVACH_POLICY_APPROVAL_REQUIRED=true` to require approval before policy
activation. A policy manager can create, simulate and compare immutable
versions. An administrator with the operator key can record an approval or
rejection. Named authors cannot review their own newly created versions.
Submit the decision at `POST /v1/policies/{id}/approval`. A resolved version stays
immutable. Activate or roll back to an approved version. Compare versions
using `GET /v1/policies/{id}/compare/{candidate_id}`.

Integration tests exercise all six roles, expired credentials, approval
separation, principal provenance, and database isolation across two
synthetic tenants. This profile uses one database and one set of roles per
deployment. Shared-process multi-tenant routing, identity federation and
self-service credential management remain pending.

## Optional shared API process

The shared API factory runs up to eight tenant runtimes in one process.
Each tenant keeps a separate, migrated SQLite or PostgreSQL database already bound to its
named role keyfile through the existing tenant startup path. Each child
has its own database engine, model runtime, queues and configured webhook
worker. Requests are routed by authenticated API credential, and the
existing role checks apply within the selected child. Duplicate tenant
names, credential digests and database file identities fail startup.

Store an array of per-tenant settings in a protected JSON file. Each entry
requires an absolute SQLite or explicit `postgresql+psycopg` `database_url` and `role_keyfile`. From `p0`,
set `KAVACH_SHARED_SETTINGS_FILE` to that file and run
`uvicorn shared_tenants:create_app --factory --host 127.0.0.1`. Keep database
files, keyfiles and model files operator-controlled. This mode exposes the versioned API. Identity and optional resource
budgets are persisted in each tenant database.

For PostgreSQL, provision one database and one restricted login per tenant.
Revoke database CONNECT from PUBLIC and grant it only to the intended
roles. Migrate and bind each database using the single-tenant startup path
before enabling the gateway. Keep backups and restoration targets separate.

Optional Redis requires one private server instance per tenant, named ACL
credentials, a cache secret and a model version. Permit INFO for startup
identity checking, PING for readiness, and the cache commands required by
the service. Startup rejects unreachable instances and duplicate server
identities, including aliases. Cache keys use tenant namespaces and
tenant-derived digests. Configure separate network access and credentials
for each instance. Existing runtime fallback applies after startup if
Redis becomes unavailable. The existing per-deployment profile
continues to support PostgreSQL and Redis.

## Managed service identities

After applying all migrations, set `KAVACH_MANAGED_IDENTITY=true` or enable
`managed_identity` in the shared tenant's settings. Keep a named
administrator in the tenant's operator-managed keyfile. The identity
API manages the five non-administrator roles and reserves keyfile
principal names. Managed authentication checks current database state
on every request. Database lookup failures reject managed authentication.

Administrators can create and list users at `/v1/identity/users`, set their
active status, and create or list expiring credentials under each user.
The credentials endpoint returns a new secret only on creation or rotation.
Store it securely. The service stores only its SHA-256 digest. Rotation
revokes the prior key in the same transaction. Deactivation revokes current
keys, and reactivation requires a new key. The administrative events
endpoint returns persisted actor, action, target and timestamp.

### Credential scopes and migration

On credential creation, pass an explicit `scopes` array such as
`["jobs:create", "jobs:read"]`. An empty array grants only status and
caller introspection. For compatibility, creation without a scope list
stores the current role ceiling. Migration 0024 freezes previously unscoped keys at their matching role's
existing permissions. Keys with the resource/action scope format from
migration 0020 retain their original resource permissions. Issuance
accepts those names for older clients. Prefer granular scope names for
new keys. Rotation keeps the key's scope format. The service
checks the intersection of the current role, stored scopes, and existing
operator and resource checks. Unknown protected paths default to denied for
managed keys. Keyfile callers keep their existing role access.

Inspect stored scopes from the administrator credential inventory.
`GET /v1/auth/whoami` returns the effective scopes and immutable identifier
for the current managed credential. Rotation keeps the previous scopes by
default and accepts an explicit subset. Successful rotation creates a new
identifier and revokes the original. Downgrading migration 0024 revokes granular credentials. Downgrading
migration 0020 revokes active managed credentials to prevent an upgrade
to role-wide access.

Managed text, audio and video job submissions made after migration 0023
bind to their issuing credential. Workers recheck it at claim and
publication. Media job creation requires both media processing and job
creation scopes. Workers cancel queued work when the issuer can no
longer authorize it and discard results that reach publication after
invalidation. An in-flight runtime may continue until its existing
cancellation point or deadline. Historical jobs maintain their prior
tenant-bound semantics.

### Managed role changes and independent approval

A named keyfile administrator can request a new managed role with
`POST /v1/identity/users/{principal}/role-changes` and the new `role` and
`reason`. Reasons are `assignment`, `least_privilege`, `incident_response`,
or `correction`. With `KAVACH_IDENTITY_ROLE_APPROVAL_REQUIRED=true`, the
request remains pending for up to one hour. Review it via
`GET /v1/identity/role-changes`. A second named administrator can approve
or reject using `POST /v1/identity/role-changes/{id}/{action}` and the
recorded `request_digest`. The requester can cancel or execute an
approved action. Each request binds to the prior role revision and can
execute once. Keep two distinct on-call keyfile administrator identities
when enabling the requirement. Without the setting, role change requests
are recorded and applied in the same transaction.

Each applied role change revokes the user's outstanding credentials.
Issue replacement keys with the new role's scopes. Audit Timeline includes
identity events under the Identity filter. Independent approval for operations beyond managed role changes remains open.

### Optional browser sessions

After migration 0025, configure managed identities and set
`KAVACH_BROWSER_SESSION_ORIGIN` to the exact HTTPS dashboard origin,
including the port if applicable. Leave the origin unset to disable
session authentication. Set `KAVACH_BROWSER_SESSION_TTL` for a fixed
lifetime of 60 seconds to eight hours, with a default of 30 minutes.
A session expires no later than its issuing managed credential.

In Settings, enter a managed API key to start a browser session. The
dashboard clears the key after exchanging it. Programmatic clients can
continue sending `X-API-Key`. An explicitly supplied API key always
takes precedence, including when invalid. Operator keyfile administrators
use header authentication for privileged administration and recovery.

`POST /v1/auth/sessions` issues a new opaque identifier generated by the
Python secrets library, with a Secure, HttpOnly, SameSite=Strict host
cookie. The database stores only a token digest. Cookie-authenticated
writes require an exact Origin match and an `X-CSRF-Token` value that
matches the session's separate CSRF cookie and stored digest. Session
rotation replaces both tokens without extending the absolute expiry.
Logout invalidates the stored token and clears both cookies. Named
keyfile administrators can list and terminate sessions. User deactivation,
role changes and credential revoke or rotation invalidate the issuer
lookup on subsequent requests. Session audit events record identifiers,
never tokens.

Serve the dashboard and API under one HTTPS origin, with TLS at the
trusted ingress. Protect that entire origin from untrusted scripts and
HTML. Same-origin script compromise can still act as the session holder.
A request already executing when its credential is revoked may finish.
This profile uses managed credentials for bootstrap and has no external
identity provider or MFA. Browser cookie sessions survive restart and
are bound to the tenant database. In shared API mode, serve the dashboard
through the same-origin ingress if using the browser UI.

### Tenant Resource Governor

Set `KAVACH_RESOURCE_GOVERNOR=true` for a keyfile-authenticated deployment
or `resource_governor: true` for selected shared tenant settings. A named
keyfile administrator can inspect or set `/v1/resources/budget`. The PUT
replaces the full configuration, applying defaults to omitted fields.

| Field | Default | Supported range |
| --- | ---: | --- |
| `requests_per_minute` | 600 | 1–6000 |
| `concurrent_requests` | 16 | 1–32 per tenant and API process |
| `pending_jobs` | 100 | 1–1000, subject to existing queue limits |
| `active_jobs` | 3 | 1–3 leases per tenant database |
| `inference_concurrency` | 8 | 1–8 per process, subject to configured executor capacity |
| `moderation_batch_size` | 16 | 1–16 items |
| `evaluation_samples` | 32 | 2–32 samples per submission |
| `candidate_sample_percent` | 100 | 0–100%, capped by the deployment stage |
| `media_job_seconds` | 180 | 1–180 seconds, subject to existing media limits |
| `webhook_attempts` | 5 | 1–5 attempts per delivery |
| `pending_webhooks` | 1000 | 1–10000 queued or leased deliveries |
| `retained_webhooks` | 10000 | 1–100000 unexpired delivery records |
| `job_retention_seconds` | 86400 | 60–86400 seconds, subject to existing retention |
| `media_body_bytes` | 8388608 | 1024–8388608 bytes of encoded request body |

The request limit uses a single fixed minute window per tenant database,
including admitted requests that later fail validation or hit a queue limit.
Concurrency and rate denial return HTTP 429, a quota identifier, and
`Retry-After`. The tenant budget endpoint stays reachable for recovery.
Media body rejection returns HTTP 413. Request counts contain aggregate
admission data. Queue counts describe retained job rows. Runtime settings
continue to cap queue size and model execution, and expired worker leases
can be reclaimed by subsequent claims.

The request concurrency cap applies after authentication to the governed
API path. Multiple API processes each enforce their own concurrency cap.
Separate queue workers and bounded backend settings constrain each tenant's
application resources in a shared host process. Use operating-system
resource controls for CPU, memory, and host isolation. Dedicated request limits govern authenticated inference, moderation batches,
evaluation sample counts, candidate sampling, media worker duration and
webhook retries. Admission reports 429 for exhausted request, job,
inference, batch and evaluation budgets. CPU work already executing in a
thread may finish after a response or job deadline. Broad storage
accounting, webhook queue admission and distributed scheduling remain open.

### Identity Center

Connect with a named tenant keyfile administrator in the dashboard.
Identity Center uses tenant-bound endpoints for the overview, user
directory, key inventory, role requests, session termination and
resource usage. A role approval still requires a second named
administrator where enabled. The dashboard shows new credential secrets
only in the issuance or rotation response, then clears the display on
dismissal, navigation or credential change. Identity events from this
workspace can be filtered in Audit Timeline.
