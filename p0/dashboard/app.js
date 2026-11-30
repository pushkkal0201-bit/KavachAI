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

async function resolveReview(record, status, actions) {
  actions.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  try {
    await request(`/v1/reviews/${encodeURIComponent(record.id)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ status }),
    });
    await refreshReviews();
  } catch (error) {
    element("review-status").textContent = error.message;
    actions.querySelectorAll("button").forEach((button) => { button.disabled = false; });
  }
}

async function refreshReviews() {
  const body = element("review-rows");
  const table = element("review-table");
  body.replaceChildren();
  table.hidden = true;
  try {
    const records = await request("/v1/reviews");
    for (const record of records) {
      const row = body.insertRow();
      addText(row, record.content_ref);
      addText(row, record.category);
      addText(row, new Date(record.created_at * 1000).toLocaleString());
      const actions = row.insertCell();
      for (const [label, status] of [["Approve", "approved"], ["Reject", "rejected"]]) {
        const button = document.createElement("button");
        button.textContent = label;
        button.type = "button";
        button.className = "secondary";
        button.setAttribute("aria-label", `${label} ${record.content_ref}`);
        button.addEventListener("click", () => resolveReview(record, status, actions));
        actions.append(button);
      }
    }
    table.hidden = records.length === 0;
    element("review-status").textContent = records.length ? "" : "No open reviews.";
  } catch (error) {
    element("review-status").textContent = error.message;
  }
}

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
