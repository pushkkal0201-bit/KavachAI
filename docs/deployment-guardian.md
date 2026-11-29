# Deployment Guardian

Deployment Guardian coordinates a verified, bounded advisory text worker.
The configured champion remains authoritative through shadow, canary, pause,
abort and rollback. The deployment API has no serving promotion action.
The `PROMOTION_PENDING` and `ACTIVE` schema states are reserved for future
release authorization. A configuration marked `production` cannot start
the advisory worker through this API.

## API and state transitions

Use tenant role credentials and the configured operator key. Administrators
and ML engineers can create a configuration at `POST /v1/deployments`.
Provide the registered champion and candidate digests, environment, ordered
canary percentages, shadow percentage and optional health budgets. Both
versions must be in the same family. A single configuration owns each
champion–candidate pair in the service's tenant database.

Apply transitions through `POST /v1/deployments/{id}/transitions`. Each
request carries an `operation_id` (32 lowercase hex digits), the
`expected_revision`, an `action`, a reason and an optional reference.
Retry with the identical payload and actor to get the original result.
Concurrent updates with stale revisions receive HTTP 409.

| Action | From | To |
| --- | --- | --- |
| `request_evaluation` | Draft | Evaluation required |
| `bind_evaluation` | Evaluation required | Approval required |
| `bind_approval` | Approval required | Approved for shadow |
| `start_shadow` | Approved for shadow | Shadow active |
| `prepare_canary` | Shadow active | Canary ready |
| `advance` | Canary ready or canary active | Next advisory canary stage |
| `pause` | Shadow or canary active | Paused |
| `abort` | Any pre-serving workflow state | Aborted |
| `rollback` | Shadow active, canary ready or active, paused | Rolled back |
| `retire` | Aborted or rolled back | Retired |

Evaluation binding requires the signed model comparison identifier.
Approval binding requires the identifier of the current independent
advisory approval event. Named administrators perform transitions from
approval binding onward. Read-only list, detail, health and signed event
history are available to administrators, engineers and auditors.

## Advisory worker and health

Configure the existing [shadow worker](model-lifecycle.md#shadow-inference)
and restart with the approved candidate. Match its digests to the
deployment. Deterministic keyed assignment applies the shadow or stage
percentage to bounded candidate execution. For a managed pair, a draft,
paused, aborted or rolled-back deployment disables candidate sampling.
An in-flight sample may finish, and an observation from an earlier
revision cannot affect current health.

Health requires comparable samples within the configured failure,
disagreement and mean elapsed-time budgets. Missing or insufficient
observations block manual progression. An observed budget breach pauses
the deployment and records a signed system event. Existing shadow
Prometheus counters cover outcomes and `kavach_deployment_auto_pauses_total`
counts automatic pauses. Calibration, prediction drift, resource
utilization and numerical drift are outside this health gate.

Rollback checks the configured champion and its local digest, then stores
the pending and terminal events atomically. It disables candidate sampling
and retains the champion used throughout the rollout. This workflow
therefore verifies advisory rollback. Restoring a formerly serving model
requires a separate production serving integration.

The service never saves submitted text in deployment records. Audit events
contain actor, role, tenant, timestamps, revision, reason and prior health
when applicable. A successful synthetic run verifies workflow and runtime
integration. Representative validation and production release approval
remain separate requirements.

## Reproduce the CPU integration

With the ONNX requirements installed, run from `p0`:

```bash
KAVACH_GUARDIAN_EVIDENCE=guardian-evidence.json python -m pytest -q test_shadow.py
```

The fixture executes two constant-logit ONNX graphs against benign text.
It exercises HTTP authorization, concurrent revision checks, signed
history, distinct shadow and canary observations, automatic timeout pause,
idempotent rollback and restart recovery. The
[recorded local run](evidence/guardian-synthetic-cpu.json) contains one
observation per stage and one rollback measurement. These timings are
single observations of the test workload.

## Dashboard

Open **Deployment Guardian**, enter the deployment operator key, and
refresh the list with a named API credential. Administrators and ML
engineers can create a configuration. After selecting and inspecting one,
the dashboard shows its revision, champion and candidate, advisory
allocation, observations, missing evidence and signed history. Transition
controls follow the caller's role and current state. Confirm the displayed
revision before applying a transition. An administrator uses a signed
model comparison or approval identifier when the transition requests it.

See the [22-page dashboard audit](dashboard-verification.md) for connected
features and browser coverage.
