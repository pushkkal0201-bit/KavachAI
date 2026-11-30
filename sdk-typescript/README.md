# KavachAI TypeScript SDK

From this directory, install the locked build dependency with `npm ci`.
Run `npm test` to compile the SDK and exercise the HTTP contracts. Use
`npm pack` to build the installable package. The SDK uses the native Fetch
API on Node 20+ or supported browsers.

```ts
import { KavachClient } from "@kavachai/sdk";

const client = new KavachClient({ baseUrl: "http://127.0.0.1:8000" });
const result = await client.moderate("The garden opens on Saturday.");
const decision = await client.createDecision({ text: "The garden opens on Saturday." });
console.log(result.decision, decision.id);
```

The client supports synchronous and ordered batch moderation, durable text
and media jobs, cancellation, manual retry, and decision passport lookup,
replay, and signature verification. Set `apiKey` when the service uses
`API_KEY`. Keep private API keys in trusted application code and use a
server-side client for browser applications that cannot keep secrets.

Requests accept an AbortSignal and use a bounded per-attempt deadline. Only
reads retry automatically. A timed-out write may have reached the service.
Handle non-success responses with `KavachHttpError.status`.

## Managed identity

```ts
const admin = new KavachClient({ baseUrl, apiKey: adminKey });
await admin.createUser("job-reader", "developer");
const issued = await admin.issueCredential("job-reader", {
  name: "Reporting", lifetime_seconds: 3600, scopes: ["jobs:read"],
});
const reader = new KavachClient({ baseUrl, apiKey: issued.token });
const account = await reader.whoami();
await admin.revokeCredential(issued.id);
```

Use a named keyfile administrator for administrative operations.
Keep returned tokens out of logs. The client also supports role-change
review, session inventory and revocation, budgets, activity, audit,
Safety Graph, and release evidence. Set `KAVACH_SDK_IDENTITY_URL` and
`KAVACH_SDK_IDENTITY_KEY` for the live identity contract fixture. Use a
disposable managed tenant for mutation tests.

### Human review queue

`listReviews({status: "open", limit: 25})` returns a typed page; pass its
`next_cursor` as `cursor` for the next page. `resolveReview(id, "approved",
"policy_applies")` submits an authorized resolution, and `reviewHistory(id)`
retrieves the attributed event. Existing role and tenant checks apply.
