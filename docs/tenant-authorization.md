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
rejection at `POST /v1/policies/{id}/approval`. A resolved version stays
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
files, keyfiles and model files operator-controlled. This initial mode
exposes the versioned API only. Shared-schema isolation, identity
administration and tenant-level process resource budgets remain open.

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

After applying migration 0019, set `KAVACH_MANAGED_IDENTITY=true` or enable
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

This profile uses the existing role permission matrix. Migration 0020 adds
optional credential scopes. Supply a list of resource/action pairs (for
example `["decisions:read"]`) on credential creation. Supported resource
names correspond to the versioned role-controlled route families, with
`:read` for GET and `:write` for mutation methods. The role check remains
authoritative: a scope cannot grant a forbidden role operation. Status and
whoami remain readable for authenticated credentials. An empty list denies
all other scoped operations. A missing/null scope list retains the existing
role-only profile for compatibility. Rotation inherits existing scopes
when omitted and cannot expand a restricted key. Downgrading migration
0020 revokes all active managed credentials before removing the scope
column, so restrictions cannot silently disappear.

Identity administration events are available in the authorized
`/v1/audit-timeline?kind=identity` feed. They are persisted but unsigned;
no signature assurance is implied.

Managed role changes, browser sessions, managed administrators,
multi-party approval and tenant resource budgets remain future increments.
The keyfile remains the recovery authority.
