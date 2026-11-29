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

  private jobPath(kind: MediaKind | "text", id: string): string {
    const collection = kind === "text" ? "/v1/jobs" : `/v1/media/${kind}/jobs`;
    return `${collection}/${resourceId(id)}`;
  }

  private async send<T>(
    method: "GET" | "POST", path: string, body?: unknown, signal?: AbortSignal, requestHeaders?: HeadersInit,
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
