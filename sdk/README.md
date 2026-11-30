# KavachAI Python client

Install with `python -m pip install ./sdk` from a repository checkout.
Use `KavachClient(base_url, api_key)` as a context manager. It provides
text moderation, readiness and durable job submission, lookup, cancellation
and retry. HTTP errors are raised by HTTPX.

Run `kavachai-smoke --url http://127.0.0.1:8000` against a migrated local API
with its worker enabled. Set `KAVACH_CLIENT_API_KEY` if the service uses an
API key. This command exercises readiness, synchronous moderation and a
synthetic durable job, and reports the observed outcomes as JSON.

## Managed identity

Use a named keyfile administrator for administration. Obtain the allowed
scope names via `identity_roles()` and keep returned tokens out of logs.

```python
from kavachai import KavachClient

with KavachClient(service_url, admin_key) as admin:
    admin.create_user("job-reader", "developer")
    issued = admin.issue_credential("job-reader", "Reporting", 3600, ["jobs:read"])
    with KavachClient(service_url, issued["token"]) as reader:
        account = reader.whoami()
    admin.revoke_credential(issued["id"])
```

The SDK also supports role-change review, session inventory and revocation,
tenant budgets, activity, audit, Decision Passports, graphs, and release
evidence. The live identity contract test uses `KAVACH_SDK_IDENTITY_URL`
and `KAVACH_SDK_IDENTITY_KEY` targeting a disposable managed tenant.

### Human review queue

Use `client.list_reviews(status="open", limit=25)` and pass `next_cursor`
from the returned page to the next request. `resolve_review(id, "approved",
"policy_applies")` records an authorized decision; `review_history(id)`
reads its existing attributed event. Existing role and tenant checks apply.
