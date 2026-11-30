import assert from "node:assert/strict";
import { test } from "node:test";

import { KavachClient, KavachHttpError } from "../dist/index.js";

test("moderation uses the API key, ordered batch input, and JSON", async () => {
  const client = new KavachClient({
    baseUrl: "http://127.0.0.1:8000/",
    apiKey: "synthetic-key",
    fetch: async (url, options) => {
      assert.equal(url, "http://127.0.0.1:8000/v1/moderate/batch");
      assert.equal(options.method, "POST");
      assert.equal(options.headers.get("X-API-Key"), "synthetic-key");
      assert.deepEqual(JSON.parse(options.body), {items: [{text: "First"}, {text: "Second"}]});
      return Response.json([{decision: "REVIEW"}, {decision: "REVIEW"}]);
    },
  });
  assert.equal((await client.moderateBatch(["First", "Second"])).length, 2);
});

test("transient reads retry and write operations remain single attempt", async () => {
  let attempts = 0;
  const client = new KavachClient({
    fetch: async (_url, options) => {
      attempts += 1;
      if (options.method === "GET" && attempts === 2) return Response.json({status: "queued"});
      return new Response(null, {status: 503});
    },
  });
  assert.equal((await client.getTextJob("a".repeat(32))).status, "queued");
  await assert.rejects(client.submitTextJob("synthetic"), (error) => error instanceof KavachHttpError && error.status === 503);
  assert.equal(attempts, 3);
});

test("cancellation uses the modality route and accepts an empty 204 response", async () => {
  const client = new KavachClient({
    fetch: async (url, options) => {
      assert.match(url, /\/v1\/media\/audio\/jobs\/[a-f0-9]{32}\/cancel$/);
      assert.equal(options.method, "POST");
      return new Response(null, {status: 204});
    },
  });
  assert.equal(await client.cancelJob("audio", "a".repeat(32)), undefined);
});

test("decision idempotency sends the caller's key", async () => {
  const client = new KavachClient({ fetch: async (_url, options) => {
    assert.equal(options.headers.get("Idempotency-Key"), "synthetic-request-1");
    return Response.json({id: "a".repeat(32)});
  }});
  assert.equal((await client.createDecision({text: "Garden"}, undefined, "synthetic-request-1")).id, "a".repeat(32));
});

test("abort prevents an outgoing request", async () => {
  const signal = AbortSignal.abort();
  const client = new KavachClient({fetch: async () => assert.fail("unexpected request")});
  await assert.rejects(client.getTextJob("a".repeat(32), signal), {name: "AbortError"});
});


test("live API supports text, durable jobs, and decision replay", { skip: !process.env.KAVACH_TS_TEST_URL }, async () => {
  const client = new KavachClient({ baseUrl: process.env.KAVACH_TS_TEST_URL, apiKey: process.env.API_KEY });
  assert.equal((await client.moderate("The garden is open.")).decision, "REVIEW");
  const {id} = await client.submitTextJob("The garden is open.");
  let job;
  for (let attempt = 0; attempt < 50; attempt += 1) {
    job = await client.getTextJob(id);
    if (job.status === "succeeded") break;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  assert.equal(job.status, "succeeded");
  assert.equal(job.result.decision, "REVIEW");
  const passport = await client.createDecision({text: "The garden is open."});
  assert.deepEqual(await client.getDecision(passport.id), passport);
  assert.deepEqual(await client.replayDecision(passport.id), passport.assessment);
  const open = await client.listReviews({status: "open", category: "moderation"});
  assert.ok(open.items.some((review) => review.id === passport.review_id));
  await client.resolveReview(passport.review_id, "approved", "policy_applies");
  assert.equal((await client.reviewHistory(passport.review_id))[0].reason_code, "policy_applies");
});

test("managed identity sends encoded filters and scoped credential payloads", async () => {
  const called = [];
  const client = new KavachClient({apiKey: "fixture", fetch: async (url, options) => {
    const parsed = new URL(url);
    called.push(options.method);
    assert.equal(options.headers.get("x-api-key"), "fixture");
    if (options.method === "GET") {
      assert.equal(parsed.searchParams.get("active"), "false");
      return Response.json([]);
    }
    if (options.method === "POST") {
      assert.deepEqual(JSON.parse(options.body).scopes, ["jobs:read"]);
      return Response.json({id: "a".repeat(32), token: "one-time"});
    }
    return new Response(null, {status: 204});
  }});
  assert.deepEqual(await client.listUsers({active: false}), []);
  const key = await client.issueCredential("fixture-user", {name: "Fixture", lifetime_seconds: 60, scopes: ["jobs:read"]});
  await client.revokeCredential(key.id);
  assert.throws(() => client.getUser("../unsafe"), /managed user identifier/);
  assert.deepEqual(called, ["GET", "POST", "DELETE"]);
});

test("live scoped credential rotation, authorization and identity audit", {
  skip: !process.env.KAVACH_SDK_IDENTITY_URL || !process.env.KAVACH_SDK_IDENTITY_KEY,
}, async () => {
  const baseUrl = process.env.KAVACH_SDK_IDENTITY_URL;
  const operator = new KavachClient({baseUrl, apiKey: process.env.KAVACH_SDK_IDENTITY_KEY});
  const principal = `ts-${globalThis.crypto.randomUUID()}`;
  await operator.createUser(principal, "developer");
  try {
    assert.equal((await operator.listUsers({search: principal}))[0].principal, principal);
    const issued = await operator.issueCredential(principal, {
      name: "Identity test", lifetime_seconds: 120, scopes: ["jobs:read"],
    });
    const limited = new KavachClient({baseUrl, apiKey: issued.token});
    assert.deepEqual((await limited.whoami()).scopes, ["jobs:read"]);
    await assert.rejects(limited.moderate("Garden"), (error) => error instanceof KavachHttpError && error.status === 403);
    const replacement = await operator.rotateCredential(issued.id, {name: "Replacement", lifetime_seconds: 120});
    assert.deepEqual(replacement.scopes, ["jobs:read"]);
    await assert.rejects(limited.whoami(), (error) => error instanceof KavachHttpError && error.status === 401);
    assert.ok((await operator.auditTimeline({kind: "identity"})).items.length);
    await operator.revokeCredential(replacement.id);
  } finally {
    await operator.setUserStatus(principal, false);
  }
});


test("review pagination and resolution use typed query and reason fields", async () => {
  const id = "a".repeat(32);
  const client = new KavachClient({apiKey: "fixture", fetch: async (url, options) => {
    const parsed = new URL(url);
    assert.equal(options.headers.get("x-api-key"), "fixture");
    if (parsed.pathname.endsWith("/page")) {
      assert.equal(parsed.searchParams.get("cursor"), "1.0," + id);
      assert.equal(parsed.searchParams.get("category"), "privacy");
      return Response.json({items: [], next_cursor: null});
    }
    if (options.method === "POST") {
      assert.equal(parsed.pathname, `/v1/reviews/${id}/resolve`);
      assert.deepEqual(JSON.parse(options.body), {status: "rejected", reason_code: "insufficient_evidence"});
      return Response.json({id, status: "rejected"});
    }
    assert.equal(parsed.pathname, `/v1/reviews/${id}/events`);
    return Response.json([]);
  }});
  assert.deepEqual((await client.listReviews({category: "privacy", cursor: "1.0," + id})).items, []);
  assert.equal((await client.resolveReview(id, "rejected", "insufficient_evidence")).status, "rejected");
  assert.deepEqual(await client.reviewHistory(id), []);
  assert.throws(() => client.reviewHistory("../unsafe"));
});
