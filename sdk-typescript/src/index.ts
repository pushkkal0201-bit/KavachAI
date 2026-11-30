export type Decision = "ALLOW" | "REVIEW" | "BLOCK";
export type MediaKind = "audio" | "video";
export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type Source = "text" | "image" | MediaKind | "guardrail" | "privacy";

export interface Moderation {
  decision: Decision;
  scores: Record<string, number>;
  signals: string[];
  matched_labels: string[];
  reason: string;
}
export interface Submission { id: string }
export interface Job<T> extends Submission {
  status: JobState;
  attempts: number;
  result: T | null;
}
export interface TimedFinding {
  start: number;
  end: number;
  coverage: "classifier" | "heuristics";
  moderation: Moderation;
}
export interface AudioAssessment {
  decision: "REVIEW";
  revision: string;
  manifest_digest: string;
  language: string | null;
  language_confidence: number | null;
  duration_seconds: number;
  coverage: "speech" | "no_speech";
  segments: Array<{ start: number; end: number; text: string }>;
  findings: TimedFinding[];
}
export interface VideoAssessment {
  decision: "REVIEW";
  duration_seconds: number;
  frame_interval_seconds: number;
  coverage: Record<string, string>;
  frames: Array<{ timestamp: number; scores: Record<string, number> }>;
  audio: AudioAssessment | null;
  subtitles: TimedFinding[];
  scores: Record<string, number>;
  signals: string[];
  audio_tracks: number;
  subtitle_tracks: number;
}
export type MediaAssessment<K extends MediaKind> = K extends "audio" ? AudioAssessment : VideoAssessment;

export interface DecisionInput {
  text?: string;
  image?: { data: string };
  audio_job_id?: string;
  video_job_id?: string;
  guardrail?: { stage: "input" | "output"; text: string };
  privacy_text?: string;
  policy_id?: string;
  aggregation?: { weights?: Partial<Record<Source, number>>; disagreement_gap?: number };
}
export interface Assessment {
  decision: "REVIEW";
  categories: Record<string, {
    score: number;
    contributions: Partial<Record<Source, number>>;
    disagreement: boolean;
  }>;
  uncertainties: string[];
  policy: {
    decision: "REVIEW";
    priority: "standard" | "escalated";
    policy_id: string | null;
    score: number;
    contributions: Record<string, number>;
  };
}
export interface Passport extends Submission {
  created_at: number;
  review_id: string;
  schema_version: 1;
  evidence: Array<{
    source: Source;
    coverage: "model" | "heuristic" | "partial" | "unavailable" | "empty";
    scores: Record<string, number>;
    signals: string[];
    models: Record<string, string>;
    entity_counts: Record<string, number>;
    reference: string | null;
    unknown_model_version: boolean;
  }>;
  assessment: Assessment;
  aggregation: { weights: Partial<Record<Source, number>>; disagreement_gap: number };
  policy_snapshot: {
    id: string;
    created_at: number;
    weights: Record<string, number>;
    escalation_threshold: number;
  } | null;
  signature: { algorithm: "Ed25519"; key_id: string; value: string } | null;
  actor?: { tenant: string; principal: string; role: string } | null;
}
export interface Verification {
  status: "unsigned" | "verified" | "unknown_key" | "invalid";
  key_id: string | null;
}
export interface ClientOptions {
  baseUrl?: string;
  apiKey?: string;
  timeoutMs?: number;
  /** Additional attempts for GET requests only. */
  readRetries?: number;
  fetch?: typeof globalThis.fetch;
}

export class KavachHttpError extends Error {
  constructor(readonly status: number) {
    super(`KavachAI returned HTTP ${status}`);
    this.name = "KavachHttpError";
  }
}

const RETRYABLE = new Set([429, 502, 503, 504]);

function resourceId(id: string): string {
  if (!/^[a-f0-9]{32}$/.test(id)) throw new TypeError("Expected a 32-character resource ID");
  return id;
}

export type ManagedRole = "ml_engineer" | "reviewer" | "developer" | "policy_manager" | "auditor";
export type RoleReason = "assignment" | "least_privilege" | "incident_response" | "correction";
export type RoleTransition = "approve" | "reject" | "cancel" | "execute";

export interface Caller {
  tenant: string;
  principal: string;
  role: ManagedRole | "administrator";
  credential_id?: string;
  scopes?: string[];
}

export interface ManagedUser {
  principal: string;
  role: ManagedRole;
  active: boolean;
  role_revision: number;
}

export interface CredentialInput {
  name: string;
  lifetime_seconds: number;
  scopes?: string[];
}

export interface CredentialRecord {
  id: string;
  principal: string;
  name: string;
  expires_at: number;
  revoked_at: number | null;
  scopes: string[] | null;
}

export interface IssuedCredential extends CredentialRecord { token: string }

export interface RoleChange {
  id: string;
  request_digest: string;
  status: "pending" | "approved" | "rejected" | "cancelled" | "executed";
  reviewer: string | null;
  reviewed_at: number | null;
  executed_at: number | null;
  action: {
    tenant: string;
    principal: string;
    current_role: ManagedRole;
    proposed_role: ManagedRole;
    role_revision: number;
    requester: string;
    reason: RoleReason;
    created_at: number;
    expires_at: number;
    approval_required: boolean;
  };
}

export interface BrowserSession {
  id: string;
  tenant: string;
  credential_id: string;
  created_at: number;
  expires_at: number;
}

export interface ResourceBudget {
  requests_per_minute: number;
  concurrent_requests: number;
  pending_jobs: number;
  active_jobs: number;
  media_body_bytes: number;
  inference_concurrency: number;
  moderation_batch_size: number;
  evaluation_samples: number;
  candidate_sample_percent: number;
  media_job_seconds: number;
  webhook_attempts: number;
  pending_webhooks: number;
  retained_webhooks: number;
  job_retention_seconds: number;
}

export interface ResourceUsage {
  budget: ResourceBudget;
  window_started_at: number;
  accepted_requests: number;
  rejected_requests: number;
  pending_jobs: number;
  active_jobs: number;
  completed_jobs: number;
  active_inference: number;
  failed_jobs: number;
  pending_webhooks: number;
  retained_webhooks: number;
}

export interface TenantOverview {
  tenant: string;
  database: string;
  redis: string;
  job_worker: boolean;
  resource_governor: boolean;
  browser_sessions: boolean;
  role_approval_required: boolean;
  active_users: number;
  credentials: number;
  active_credentials: number;
  active_sessions: number;
}

export interface Page<T> { items: T[]; next_cursor: string | null }
export type ReviewStatus = "open" | "approved" | "rejected";
export type ReviewCategory = "moderation" | "guardrail" | "privacy" | "appeal";
export type ReviewReason = "policy_applies" | "policy_does_not_apply" | "insufficient_evidence" | "other";
export interface ReviewRecord {
  id: string;
  content_ref: string;
  category: ReviewCategory;
  status: ReviewStatus;
  created_at: number;
  resolved_at: number | null;
}
export interface ReviewFilters {
  status?: ReviewStatus | "all";
  category?: ReviewCategory;
  order?: "oldest" | "newest";
  limit?: number;
  cursor?: string;
}
export interface ReviewEvent {
  review_id: string;
  decision_id: string | null;
  policy_id: string | null;
  actor: { principal: string; role: string; tenant: string } | null;
  authorization: "tenant_role" | "legacy_api_key" | "local";
  outcome: "approved" | "rejected";
  reason_code: ReviewReason | null;
  occurred_at: number;
}

export type Query = Record<string, string | number | boolean | undefined>;

function withQuery(path: string, filters: Query): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value !== undefined) search.set(key, String(value));
  return search.size ? `${path}?${search}` : path;
}

function userPath(principal: string): string {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$/.test(principal)) throw new TypeError("Invalid managed user identifier");
  return `/v1/identity/users/${principal}`;
}

export class KavachClient {
  private readonly baseUrl: string;
  private readonly apiKey?: string;
  private readonly timeoutMs: number;
  private readonly readRetries: number;
  private readonly transport: typeof globalThis.fetch;

  constructor(options: ClientOptions = {}) {
    const origin = new URL(options.baseUrl ?? "http://127.0.0.1:8000");
    if (
      !["http:", "https:"].includes(origin.protocol) || origin.username || origin.password ||
      origin.search || origin.hash
    ) throw new TypeError("baseUrl must be an HTTP(S) service URL");
    this.baseUrl = origin.toString().replace(/\/$/, "");
    this.apiKey = options.apiKey;
    this.timeoutMs = options.timeoutMs ?? 5000;
    this.readRetries = options.readRetries ?? 1;
    if (!Number.isInteger(this.timeoutMs) || this.timeoutMs < 1 || this.timeoutMs > 180_000) {
      throw new RangeError("timeoutMs must be between 1 and 180000");
    }
    if (!Number.isInteger(this.readRetries) || this.readRetries < 0 || this.readRetries > 3) {
      throw new RangeError("readRetries must be between 0 and 3");
    }
    this.transport = options.fetch ?? globalThis.fetch.bind(globalThis);
  }

  moderate(text: string, signal?: AbortSignal): Promise<Moderation> {
    return this.send("POST", "/v1/moderate", { text }, signal);
  }

  moderateBatch(items: string[], signal?: AbortSignal): Promise<Moderation[]> {
    return this.send("POST", "/v1/moderate/batch", { items: items.map((text) => ({ text })) }, signal);
  }

  submitTextJob(text: string, signal?: AbortSignal): Promise<Submission> {
    return this.send("POST", "/v1/jobs", { text }, signal);
  }

  getTextJob(id: string, signal?: AbortSignal): Promise<Job<Moderation>> {
    return this.send("GET", this.jobPath("text", id), undefined, signal);
  }

  submitMediaJob(kind: MediaKind, base64: string, signal?: AbortSignal): Promise<Submission> {
    return this.send("POST", `/v1/media/${kind}/jobs`, { data: base64 }, signal);
  }

  getMediaJob<K extends MediaKind>(kind: K, id: string, signal?: AbortSignal): Promise<Job<MediaAssessment<K>>> {
    return this.send("GET", this.jobPath(kind, id), undefined, signal);
  }

  cancelJob(kind: MediaKind | "text", id: string, signal?: AbortSignal): Promise<void> {
    return this.send("POST", `${this.jobPath(kind, id)}/cancel`, undefined, signal);
  }

  retryFailedJob(kind: MediaKind | "text", id: string, signal?: AbortSignal): Promise<void> {
    return this.send("POST", `${this.jobPath(kind, id)}/retry`, undefined, signal);
  }

  createDecision(input: DecisionInput, signal?: AbortSignal, idempotencyKey?: string): Promise<Passport> {
    const headers = idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined;
    return this.send("POST", "/v1/decisions", input, signal, headers);
  }

  getDecision(id: string, signal?: AbortSignal): Promise<Passport> {
    return this.send("GET", `/v1/decisions/${resourceId(id)}`, undefined, signal);
  }

  replayDecision(id: string, signal?: AbortSignal): Promise<Assessment> {
    return this.send("POST", `/v1/decisions/${resourceId(id)}/replay`, undefined, signal);
  }

  verifyDecision(id: string, signal?: AbortSignal): Promise<Verification> {
    return this.send("GET", `/v1/decisions/${resourceId(id)}/verify`, undefined, signal);
  }

  whoami(signal?: AbortSignal): Promise<Caller> {
    return this.send("GET", "/v1/auth/whoami", undefined, signal);
  }

  tenantOverview(signal?: AbortSignal): Promise<TenantOverview> {
    return this.send("GET", "/v1/identity/overview", undefined, signal);
  }

  identityRoles(signal?: AbortSignal): Promise<{ roles: Record<ManagedRole, string[]> }> {
    return this.send("GET", "/v1/identity/metadata", undefined, signal);
  }

  listUsers(filters: Query = {}, signal?: AbortSignal): Promise<ManagedUser[]> {
    return this.send("GET", withQuery("/v1/identity/users", filters), undefined, signal);
  }

  createUser(principal: string, role: ManagedRole, signal?: AbortSignal): Promise<ManagedUser> {
    return this.send("POST", "/v1/identity/users", { principal, role }, signal);
  }

  getUser(principal: string, signal?: AbortSignal): Promise<ManagedUser> {
    return this.send("GET", userPath(principal), undefined, signal);
  }

  setUserStatus(principal: string, active: boolean, signal?: AbortSignal): Promise<ManagedUser> {
    return this.send("PUT", `${userPath(principal)}/status`, { active }, signal);
  }

  listCredentials(principal: string, signal?: AbortSignal): Promise<CredentialRecord[]> {
    return this.send("GET", `${userPath(principal)}/credentials`, undefined, signal);
  }

  issueCredential(principal: string, input: CredentialInput & { scopes: string[] }, signal?: AbortSignal): Promise<IssuedCredential> {
    return this.send("POST", `${userPath(principal)}/credentials`, input, signal);
  }

  rotateCredential(id: string, input: CredentialInput, signal?: AbortSignal): Promise<IssuedCredential> {
    return this.send("POST", `/v1/identity/credentials/${resourceId(id)}/rotate`, input, signal);
  }

  revokeCredential(id: string, signal?: AbortSignal): Promise<void> {
    return this.send("DELETE", `/v1/identity/credentials/${resourceId(id)}`, undefined, signal);
  }

  requestRoleChange(principal: string, role: ManagedRole, reason: RoleReason, signal?: AbortSignal): Promise<RoleChange> {
    return this.send("POST", `${userPath(principal)}/role-changes`, { role, reason }, signal);
  }

  listRoleChanges(signal?: AbortSignal): Promise<RoleChange[]> {
    return this.send("GET", "/v1/identity/role-changes", undefined, signal);
  }

  transitionRoleChange(id: string, transition: RoleTransition, requestDigest: string, signal?: AbortSignal): Promise<RoleChange> {
    if (!["approve", "reject", "cancel", "execute"].includes(transition)) throw new TypeError("Unknown role-change transition");
    return this.send("POST", `/v1/identity/role-changes/${resourceId(id)}/${transition}`, { request_digest: requestDigest }, signal);
  }

  listSessions(signal?: AbortSignal): Promise<BrowserSession[]> {
    return this.send("GET", "/v1/auth/sessions", undefined, signal);
  }

  revokeSession(id: string, signal?: AbortSignal): Promise<void> {
    return this.send("DELETE", `/v1/auth/sessions/${resourceId(id)}`, undefined, signal);
  }

  resourceUsage(signal?: AbortSignal): Promise<ResourceUsage> {
    return this.send("GET", "/v1/resources/budget", undefined, signal);
  }

  setResourceBudget(budget: Partial<ResourceBudget>, signal?: AbortSignal): Promise<ResourceBudget> {
    return this.send("PUT", "/v1/resources/budget", budget, signal);
  }

  listReviews(filters: ReviewFilters = {}, signal?: AbortSignal): Promise<Page<ReviewRecord>> {
    return this.send("GET", withQuery("/v1/reviews/page", { ...filters }), undefined, signal);
  }

  reviewHistory(id: string, signal?: AbortSignal): Promise<ReviewEvent[]> {
    return this.send("GET", `/v1/reviews/${resourceId(id)}/events`, undefined, signal);
  }

  resolveReview(id: string, status: "approved" | "rejected", reasonCode?: ReviewReason, signal?: AbortSignal): Promise<ReviewRecord> {
    return this.send("POST", `/v1/reviews/${resourceId(id)}/resolve`, {
      status, reason_code: reasonCode ?? null,
    }, signal);
  }

  activity(filters: Query = {}, signal?: AbortSignal): Promise<Page<Record<string, unknown>>> {
    return this.send("GET", withQuery("/v1/activity", filters), undefined, signal);
  }

  auditTimeline(filters: Query = {}, signal?: AbortSignal): Promise<Page<Record<string, unknown>>> {
    return this.send("GET", withQuery("/v1/audit-timeline", filters), undefined, signal);
  }

  safetyGraph(id: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("GET", `/v1/decisions/${resourceId(id)}/graph`, undefined, signal);
  }

  releaseEvidence(signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("GET", "/v1/release-evidence", undefined, signal);
  }

  evaluate(dataset: Record<string, unknown>, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("POST", "/v1/evaluations", dataset, signal);
  }

  listEvaluations(signal?: AbortSignal): Promise<Record<string, unknown>[]> {
    return this.send("GET", "/v1/evaluations", undefined, signal);
  }

  compareEvaluations(baseline: string, candidate: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("GET", `/v1/evaluations/${resourceId(baseline)}/compare/${resourceId(candidate)}`, undefined, signal);
  }

  listModelVersions(operatorKey: string, family?: string, signal?: AbortSignal): Promise<Record<string, unknown>[]> {
    return this.send("GET", withQuery("/v1/model-lifecycle/versions", { family }), undefined, signal, {
      "X-Operator-Key": operatorKey,
    });
  }

  registerModelArtifact(manifest: Record<string, unknown>, operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("POST", "/v1/models", manifest, signal, { "X-Operator-Key": operatorKey });
  }

  submitModelVersion(card: Record<string, unknown>, operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("POST", "/v1/model-lifecycle/versions", card, signal, { "X-Operator-Key": operatorKey });
  }

  reviewModelVersion(digest: string, decision: Record<string, unknown>, operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    if (!/^[a-f0-9]{64}$/.test(digest)) throw new TypeError("Expected a lowercase SHA-256 digest");
    return this.send("POST", `/v1/model-lifecycle/versions/${digest}/review`, decision, signal, {
      "X-Operator-Key": operatorKey,
    });
  }

  listDeployments(operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>[]> {
    return this.send("GET", "/v1/deployments", undefined, signal, { "X-Operator-Key": operatorKey });
  }

  createDeployment(configuration: Record<string, unknown>, operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("POST", "/v1/deployments", configuration, signal, { "X-Operator-Key": operatorKey });
  }

  deploymentHealth(id: string, operatorKey: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("GET", `/v1/deployments/${resourceId(id)}/health`, undefined, signal, {
      "X-Operator-Key": operatorKey,
    });
  }

  transitionDeployment(id: string, transition: Record<string, unknown>, operatorKey: string,
    signal?: AbortSignal): Promise<Record<string, unknown>> {
    return this.send("POST", `/v1/deployments/${resourceId(id)}/transitions`, transition, signal, {
      "X-Operator-Key": operatorKey,
    });
  }

  private jobPath(kind: MediaKind | "text", id: string): string {
    const collection = kind === "text" ? "/v1/jobs" : `/v1/media/${kind}/jobs`;
    return `${collection}/${resourceId(id)}`;
  }

  private async send<T>(
    method: "GET" | "POST" | "PUT" | "DELETE", path: string, body?: unknown, signal?: AbortSignal, requestHeaders?: HeadersInit,
  ): Promise<T> {
    const headers = new Headers(requestHeaders);
    headers.set("Accept", "application/json");
    if (this.apiKey) headers.set("X-API-Key", this.apiKey);
    const payload = body === undefined ? undefined : JSON.stringify(body);
    if (payload !== undefined) headers.set("Content-Type", "application/json");
    const attempts = method === "GET" ? this.readRetries + 1 : 1;
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      signal?.throwIfAborted();
      const timeout = AbortSignal.timeout(this.timeoutMs);
      const cancellation = signal ? AbortSignal.any([signal, timeout]) : timeout;
      try {
        const response = await this.transport(this.baseUrl + path, {
          method, headers, body: payload, signal: cancellation, redirect: "error", cache: "no-store",
        });
        if (!response.ok) {
          await response.body?.cancel();
          throw new KavachHttpError(response.status);
        }
        if (response.status === 204) return undefined as T;
        return await response.json() as T;
      } catch (error) {
        if (attempt + 1 === attempts || signal?.aborted || (
          error instanceof KavachHttpError && !RETRYABLE.has(error.status)
        )) throw error;
        await new Promise((resolve) => setTimeout(resolve, 100 * (attempt + 1)));
      }
    }
    throw new Error("KavachAI request exhausted retry budget");
  }
}
