"use strict";

const element = (id) => document.getElementById(id);
let apiKey = "";

async function request(path, { sessionOnly = false, ...options } = {}) {
  const headers = { Accept: "application/json", ...options.headers };
  if (path.startsWith("/v1/") && !("X-API-Key" in headers)) {
    if (apiKey && !sessionOnly) {
      headers["X-API-Key"] = apiKey;
    } else if (options.method && !["GET", "HEAD", "OPTIONS"].includes(options.method)) {
      const csrf = document.cookie.split("; ").find((entry) => entry.startsWith("__Host-kavach_csrf="));
      if (csrf) headers["X-CSRF-Token"] = csrf.slice("__Host-kavach_csrf=".length);
    }
  }
  if (options.body) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { ...options, headers, cache: "no-store" });
  if (!response.ok && !options.allowDegraded) {
    if (["/v1/deployments", "/v1/identity", "/v1/resources", "/v1/auth/sessions", "/v1/release-evidence", "/v1/policies", "/v1/model-lifecycle"].some((base) => path.startsWith(base))
        && response.status !== 401) {
      const error = await response.json().catch(() => ({}));
      if (typeof error.detail === "string") throw new Error(error.detail);
    }
    throw new Error(response.status === 401 ? "Enter a valid API key." : `Request failed (${response.status}).`);
  }
  return response.status === 204 ? null : response.json();
}

function addText(row, text) {
  const cell = row.insertCell();
  cell.textContent = text;
  return cell;
}

let reviewCursor = null;
let reviewGeneration = 0;
let reviewHistoryGeneration = 0;

function clearReviewHistory() {
  reviewHistoryGeneration++;
  element("review-history-result").hidden = true;
  element("review-history-result").textContent = "";
  element("review-history-status").textContent = "Select a review to inspect its history.";
}

async function inspectReview(record) {
  const generation = ++reviewHistoryGeneration;
  const result = element("review-history-result");
  const status = element("review-history-status");
  result.hidden = true;
  result.textContent = "";
  status.textContent = "Loading resolution history.";
  try {
    const events = await request(`/v1/reviews/${encodeURIComponent(record.id)}/events`);
    if (generation !== reviewHistoryGeneration) return;
    result.textContent = JSON.stringify(events, null, 2);
    result.hidden = !events.length;
    status.textContent = events.length ? "Recorded resolution history." : "No attributed resolution event.";
  } catch (error) {
    if (generation === reviewHistoryGeneration) status.textContent = error.message;
  }
}

async function resolveReview(record, status, actions, reason, generation) {
  actions.querySelectorAll("button, select").forEach((control) => { control.disabled = true; });
  try {
    await request(`/v1/reviews/${encodeURIComponent(record.id)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ status, reason_code: reason.value || null }),
    });
    if (generation !== reviewGeneration) return;
    const refreshed = reviewGeneration + 1;
    await refreshReviews();
    if (refreshed !== reviewGeneration) return;
    await inspectReview(record);
    if (refreshed === reviewGeneration) element("review-filter-status").focus();
  } catch (error) {
    if (generation !== reviewGeneration) return;
    element("review-status").textContent = error.message;
    actions.querySelectorAll("button, select").forEach((control) => { control.disabled = false; });
  }
}

async function refreshReviews(cursor = null) {
  const generation = ++reviewGeneration;
  clearReviewHistory();
  const body = element("review-rows");
  const table = element("review-table");
  const next = element("review-next");
  const first = element("review-first");
  reviewCursor = null;
  next.disabled = true;
  first.disabled = true;
  body.replaceChildren();
  table.hidden = true;
  element("review-status").textContent = "Loading reviews.";
  const status = element("review-filter-status").value;
  const query = new URLSearchParams({ status, order: element("review-filter-order").value, limit: "25" });
  const category = element("review-filter-category").value;
  if (category) query.set("category", category);
  if (cursor) query.set("cursor", cursor);
  try {
    const page = await request(`/v1/reviews/page?${query}`);
    if (generation !== reviewGeneration) return;
    const records = page.items;
    for (const record of records) {
      const row = body.insertRow();
      addText(row, record.content_ref);
      addText(row, record.category);
      addText(row, new Date(record.created_at * 1000).toLocaleString());
      const actions = row.insertCell();
      const state = document.createElement("p");
      state.textContent = record.status;
      actions.append(state);
      if (record.status === "open") {
        const reason = document.createElement("select");
        reason.setAttribute("aria-label", `Reason for ${record.content_ref}`);
        for (const [value, label] of [["", "No reason selected"], ["policy_applies", "Policy applies"], ["policy_does_not_apply", "Policy does not apply"], ["insufficient_evidence", "Insufficient evidence"], ["other", "Other"]]) {
          const option = document.createElement("option");
          option.value = value;
          option.textContent = label;
          reason.append(option);
        }
        actions.append(reason);
        for (const [label, outcome] of [["Approve", "approved"], ["Reject", "rejected"]]) {
          const button = document.createElement("button");
          button.textContent = label;
          button.type = "button";
          button.className = "secondary";
          button.setAttribute("aria-label", `${label} ${record.content_ref}`);
          button.addEventListener("click", () => resolveReview(record, outcome, actions, reason, generation));
          actions.append(button);
        }
      }
      const history = document.createElement("button");
      history.type = "button";
      history.className = "secondary";
      history.textContent = "History";
      history.setAttribute("aria-label", `History for ${record.content_ref}`);
      history.addEventListener("click", () => inspectReview(record));
      actions.append(history);
    }
    reviewCursor = page.next_cursor;
    next.disabled = !reviewCursor;
    first.disabled = !cursor;
    table.hidden = records.length === 0;
    element("review-status").textContent = records.length ? `${records.length} reviews on this page.` :
      status === "open" && !category && !cursor ? "No open reviews." : "No matching reviews.";
  } catch (error) {
    if (generation === reviewGeneration) element("review-status").textContent = error.message;
  }
}

element("review-filter").addEventListener("submit", (event) => {
  event.preventDefault();
  refreshReviews();
});
element("review-first").addEventListener("click", () => refreshReviews());
element("review-next").addEventListener("click", () => {
  if (reviewCursor) refreshReviews(reviewCursor);
});
addEventListener("kavach-auth-changed", () => {
  reviewGeneration++;
  reviewCursor = null;
  clearReviewHistory();
  element("review-rows").replaceChildren();
  element("review-table").hidden = true;
  element("review-first").disabled = true;
  element("review-next").disabled = true;
});

async function refresh() {
  element("connection-status").textContent = "";
  try {
    const health = await request("/ready", { allowDegraded: true });
    element("database").textContent = health.checks.database;
    element("redis").textContent = health.checks.redis;
  } catch {
    element("database").textContent = "Unknown";
    element("redis").textContent = "Unknown";
  }
  try {
    const result = await request("/v1/status");
    element("model").textContent = result.model_loaded ? "Yes" : "No";
  } catch (error) {
    element("model").textContent = "Unknown";
    element("connection-status").textContent = error.message;
  }
  await refreshReviews();
}

element("connection").addEventListener("submit", (event) => {
  event.preventDefault();
  apiKey = element("key").value;
  element("key").value = "";
  dispatchEvent(new Event("kavach-auth-changed"));
  refresh();
});

element("job-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const output = element("job-status");
  output.textContent = "Looking up job.";
  try {
    const job = await request(`/v1/jobs/${encodeURIComponent(element("job-id").value)}`);
    const decision = job.result ? ` · decision ${job.result.decision}` : "";
    output.textContent = `${job.status} · ${job.attempts} attempts${decision}`;
  } catch (error) {
    output.textContent = error.message;
  }
});

refresh();
