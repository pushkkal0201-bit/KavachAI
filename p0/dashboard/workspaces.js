"use strict";

const views = new Set([
  "overview", "text", "image", "audio", "video", "guardrails", "privacy",
  "reviews", "decisions", "graph", "provenance", "policy", "simulation", "models", "evaluation", "benchmarks", "deployments", "monitoring", "jobs", "activity", "audit", "integrations", "identity", "settings", "release",
]);
const preferences = document.documentElement.dataset;

function theme(value) {
  preferences.theme = value;
  const control = element("theme");
  const dark = value === "dark";
  control.textContent = dark ? "Light mode" : "Dark mode";
  control.setAttribute("aria-pressed", String(dark));
}
theme(localStorage.getItem("kavach-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
element("theme").addEventListener("click", () => {
  const value = preferences.theme === "dark" ? "light" : "dark";
  localStorage.setItem("kavach-theme", value);
  theme(value);
});

function navigate() {
  const path = location.hash.slice(1) || "overview";
  const selected = views.has(path) ? path : "overview";
  for (const panel of document.querySelectorAll("[data-views]")) {
    panel.hidden = !panel.dataset.views.split(" ").includes(selected);
  }
  for (const link of document.querySelectorAll("nav [data-view]")) {
    if (link.dataset.view === selected) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (selected === "decisions") refreshDecisions();
  if (selected === "monitoring") refreshMonitoring();
}
addEventListener("hashchange", navigate);

function value(id) { return element(id).value; }
function post(path, body, headers) {
  return request(path, { method: "POST", body: JSON.stringify(body), headers });
}
function show(id, data) {
  const output = element(id);
  output.hidden = false;
  output.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
}
function chart(id, values) {
  const list = element(id);
  list.replaceChildren();
  for (const [label, score] of Object.entries(values || {})) {
    if (typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1) continue;
    const item = document.createElement("li");
    const text = document.createElement("span");
    text.textContent = label;
    const bar = document.createElement("meter");
    bar.min = 0;
    bar.max = 1;
    bar.value = score;
    bar.setAttribute("aria-label", label);
    const number = document.createElement("span");
    number.textContent = score.toFixed(3);
    item.append(text, bar, number);
    list.append(item);
  }
  list.hidden = !list.children.length;
}
function reset(id) {
  const output = element(id);
  output.hidden = true;
  output.textContent = "";
}
function submit(id, status, task) {
  element(id).addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.submitter;
    if (button) button.disabled = true;
    element(status).textContent = "Working…";
    try {
      const message = await task(event);
      element(status).textContent = message || "";
    } catch (error) {
      element(status).textContent = error.message;
    } finally {
      if (button && button.id !== "privacy-inventory-next" && button.id !== "model-page-next" && button.id !== "dataset-list-next") button.disabled = false;
    }
  });
}
function fileData(input) {
  const file = input.files[0];
  if (!file) throw new Error("Choose a file.");
  if (file.size > 4 * 1024 * 1024) throw new Error("Choose a file up to 4 MiB.");
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

submit("text-form", "text-status", async () => {
  chart("text-chart", {});
  reset("text-result");
  const result = await post("/v1/moderate", { text: value("moderation-text") });
  chart("text-chart", result.scores);
  show("text-result", result);
  return result.decision;
});

let inventoryGeneration = 0;
let privacyCursor = null;
let modelCursor = null;
let modelFilters = null;

addEventListener("kavach-auth-changed", () => {
  inventoryGeneration++;
  privacyCursor = modelCursor = modelFilters = null;
  for (const id of ["text-batch-result", "privacy-inventory-result", "model-page-result"]) reset(id);
  for (const id of ["privacy-inventory-next", "model-page-next"]) element(id).disabled = true;
  for (const id of ["text-batch-status", "privacy-inventory-status", "privacy-inventory-delete-status", "model-page-message"]) element(id).textContent = "";
  element("privacy-inventory-id").value = "";
});

submit("text-batch-form", "text-batch-status", async () => {
  const generation = inventoryGeneration;
  reset("text-batch-result");
  const items = value("text-batch-input").split(/\r?\n/).map(text => text.trim()).filter(Boolean);
  if (!items.length || items.length > 16 || items.some(text => text.length > 4096)) {
    throw new Error("Enter 1–16 nonblank lines, each up to 4096 characters.");
  }
  const results = await post("/v1/moderate/batch", { items: items.map(text => ({ text })) });
  if (generation !== inventoryGeneration) return "";
  show("text-batch-result", results.map((result, index) => ({ item: index + 1, ...result })));
  return `${results.length} items assessed in input order.`;
});

submit("privacy-inventory-form", "privacy-inventory-status", async (event) => {
  const generation = inventoryGeneration;
  reset("privacy-inventory-result");
  const query = new URLSearchParams({ limit: "25" });
  if (event.submitter === element("privacy-inventory-next") && privacyCursor) query.set("cursor", privacyCursor);
  privacyCursor = null;
  element("privacy-inventory-next").disabled = true;
  const page = await request(`/v1/privacy/reports?${query}`);
  if (generation !== inventoryGeneration) return "";
  privacyCursor = page.next_cursor;
  element("privacy-inventory-next").disabled = !privacyCursor;
  show("privacy-inventory-result", page.items.length ? page.items : "No retained summaries.");
  return `${page.items.length} summaries · configured retention ${page.retention_seconds} seconds.`;
});

submit("privacy-inventory-delete-form", "privacy-inventory-delete-status", async () => {
  if (!confirm("Delete this retained summary?")) return "";
  const generation = inventoryGeneration;
  await request(`/v1/privacy/reports/${encodeURIComponent(value("privacy-inventory-id"))}`, { method: "DELETE" });
  if (generation !== inventoryGeneration) return "";
  element("privacy-inventory-id").value = "";
  privacyCursor = null;
  element("privacy-inventory-next").disabled = true;
  reset("privacy-inventory-result");
  return "Deletion requested. Reload the inventory to see remaining summaries.";
});

submit("model-page-form", "model-page-message", async (event) => {
  const generation = inventoryGeneration;
  reset("model-page-result");
  const next = event.submitter === element("model-page-next");
  if (!next) modelFilters = { family: value("model-page-family").trim(), status: value("model-page-status") };
  const query = new URLSearchParams({ limit: "25" });
  for (const [key, val] of Object.entries(modelFilters || {})) if (val) query.set(key, val);
  if (next && modelCursor) query.set("cursor", modelCursor);
  modelCursor = null;
  element("model-page-next").disabled = true;
  const page = await request(`/v1/model-lifecycle/versions/page?${query}`, { headers: modelOperatorHeaders() });
  if (generation !== inventoryGeneration) return "";
  modelCursor = page.next_cursor;
  element("model-page-next").disabled = !modelCursor;
  show("model-page-result", page.items.length ? page.items : "No matching model cards.");
  return `${page.items.length} model cards on this page.`;
});

submit("image-form", "image-status", async () => {
  chart("image-chart", {});
  reset("image-result");
  const result = await post("/v1/media/image/analyze", { data: await fileData(element("image-file")) });
  chart("image-chart", result.scores);
  show("image-result", result);
  refreshReviews();
  return result.decision;
});

for (const medium of ["audio", "video"]) {
  const path = `/v1/media/${medium}/jobs`;
  async function lookup() {
    const item = await request(`${path}/${encodeURIComponent(value(`${medium}-id`))}`);
    show(`${medium}-result`, item.result || item);
    element(`${medium}-cancel`).disabled = !["queued", "running", "failed"].includes(item.status);
    return item.status;
  }
  submit(`${medium}-submit`, `${medium}-status`, async () => {
    reset(`${medium}-result`);
    const response = await post(path, { data: await fileData(element(`${medium}-file`)) });
    element(`${medium}-id`).value = response.id;
    const id = response.id;
    for (let retries = 0; retries < 60; retries += 1) {
      if (value(`${medium}-id`) !== id) return "Job submitted.";
      const status = await lookup();
      if (["succeeded", "failed", "cancelled"].includes(status)) return status;
      element(`${medium}-status`).textContent = status;
      await new Promise((resolve) => setTimeout(resolve, 1500));
    }
    return "The job is still running. Check its status again.";
  });
  submit(`${medium}-lookup`, `${medium}-status`, async (event) => {
    if (event.submitter === element(`${medium}-cancel`)) {
      await post(`${path}/${encodeURIComponent(value(`${medium}-id`))}/cancel`);
    }
    reset(`${medium}-result`);
    return lookup();
  });
  element(`${medium}-id`).addEventListener("input", () => { element(`${medium}-cancel`).disabled = true; });
}

submit("guard-form", "guard-status", async () => {
  reset("guard-result");
  const result = await post("/v1/guardrails/events", { stage: value("guard-stage"), text: value("guard-text") });
  show("guard-result", result);
  return result.decision;
});
submit("privacy-form", "privacy-status", async () => {
  reset("privacy-result");
  const result = await post("/v1/privacy/inspect", {
    text: value("privacy-text"),
    mode: value("privacy-mode"),
    retain_summary: element("privacy-retain").checked,
  });
  show("privacy-result", result.text);
  const summary = { ...result.report, entities: result.entities };
  show("privacy-summary", summary);
  element("privacy-delete").disabled = !result.report.id;
  element("privacy-delete").dataset.id = result.report.id || "";
  return "Inspection complete.";
});
element("privacy-delete").addEventListener("click", async () => {
  const button = element("privacy-delete");
  try {
    await request(`/v1/privacy/reports/${encodeURIComponent(button.dataset.id)}`, { method: "DELETE" });
    button.disabled = true;
    reset("privacy-summary");
    element("privacy-status").textContent = "Stored report deleted.";
  } catch (error) {
    element("privacy-status").textContent = error.message;
  }
});

async function refreshDecisions() {
  const entries = element("decision-rows");
  entries.replaceChildren();
  const status = element("decision-list-status");
  element("decision-table").hidden = true;
  status.textContent = "Loading decisions…";
  try {
    const records = await request("/v1/decisions");
    for (const record of records) {
      const row = entries.insertRow();
      const link = document.createElement("a");
      link.href = "#provenance";
      link.textContent = record.id;
      link.addEventListener("click", () => {
        element("passport-id").value = record.id;
        element("passport-form").requestSubmit(element("passport-load"));
      });
      row.insertCell().append(link);
      addText(row, record.assessment.decision);
      addText(row, record.evidence.map((source) => source.source).join(", "));
      addText(row, new Date(record.created_at * 1000).toLocaleString());
    }
    element("decision-table").hidden = !records.length;
    status.textContent = records.length ? "" : "No decisions recorded.";
  } catch (error) {
    status.textContent = error.message;
  }
}
submit("decision-form", "decision-status", async () => {
  const body = {};
  for (const [key, field] of [["text", "decision-text"], ["audio_job_id", "decision-audio"], ["video_job_id", "decision-video"]]) {
    if (value(field).trim()) body[key] = value(field).trim();
  }
  await post("/v1/decisions", body);
  await refreshDecisions();
  refreshReviews();
  return "Decision saved and routed to review.";
});
function renderSafetyGraph(graph, items) {
  const nodes = new Map(graph.nodes.map((node) => [node.id, node]));
  items.replaceChildren();
  for (const node of graph.nodes) {
    const item = document.createElement("li");
    const detail = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = node.label;
    const fields = document.createElement("dl");
    for (const [key, value] of Object.entries(node.attributes)) {
      if (value === null) continue;
      const name = document.createElement("dt");
      name.textContent = key.replaceAll("_", " ");
      const text = document.createElement("dd");
      text.textContent = String(value);
      fields.append(name, text);
    }
    const relationships = document.createElement("ul");
    for (const edge of graph.edges.filter((item) => item.source === node.id)) {
      const relation = document.createElement("li");
      relation.textContent = `${edge.relation.replaceAll("_", " ")} ${nodes.get(edge.target).label}`;
      relationships.append(relation);
    }
    detail.append(title, fields, relationships);
    item.append(detail);
    items.append(item);
  }

}

submit("passport-form", "passport-status", async (event) => {
  element("safety-graph").hidden = true;
  element("safety-graph-status").textContent = "";
  reset("passport-result");
  chart("passport-chart", {});
  const path = `/v1/decisions/${encodeURIComponent(value("passport-id"))}`;
  if (event.submitter === element("passport-replay")) {
    const replay = await post(`${path}/replay`);
    show("passport-result", replay);
    chart("passport-chart", Object.fromEntries(Object.entries(replay.categories).map(([key, item]) => [key, item.score])));
    return "Assessment replayed.";
  }
  const record = await request(path);
  show("passport-result", record);
  try {
    const graph = await request(`${path}/graph`);
    renderSafetyGraph(graph, element("safety-graph-nodes"));
    element("safety-graph").hidden = false;
    element("safety-graph-status").textContent = graphStatus(graph);
  } catch (error) {
    element("safety-graph-status").textContent = error.message;
  }
  chart("passport-chart", Object.fromEntries(Object.entries(record.assessment.categories).map(([key, item]) => [key, item.score])));
  return record.assessment.decision;
});

submit("policy-form", "policy-status", async (event) => {
  reset("policy-result");
  if (event.submitter === element("policy-list")) {
    const versions = await request("/v1/policies");
    show("policy-result", versions.length ? versions : "No policy versions yet.");
    return "";
  }
  if (event.submitter === element("policy-create")) {
    const weights = JSON.parse(value("policy-weights"));
    const version = await post("/v1/policies", { weights, escalation_threshold: Number(value("policy-threshold")) });
    element("policy-id").value = version.id;
    show("policy-result", version);
    return "Policy version saved.";
  }
  const policy_id = value("policy-id").trim() || undefined;
  if (event.submitter === element("policy-activate")) {
    if (!policy_id) throw new Error("Enter a policy ID.");
    show("policy-result", await request(`/v1/policies/${encodeURIComponent(policy_id)}/activate`, { method: "PUT" }));
    return "Policy activated.";
  }
  const signals = value("policy-signals").split(",").map((value) => value.trim()).filter(Boolean);
  show("policy-result", await post("/v1/risk/assess", { signals, policy_id }));
  return "Simulation complete.";
});

let operatorKey = "";
function modelOperatorHeaders() {
  if (value("operator-key")) operatorKey = value("operator-key");
  element("operator-key").value = "";
  return { "X-Operator-Key": operatorKey };
}
submit("model-form", "model-status", async (event) => {
  reset("model-result");
  const headers = modelOperatorHeaders();
  const digest = value("model-digest").trim();
  if (event.submitter === element("models-register")) {
    show("model-result", await post("/v1/models", JSON.parse(value("model-manifest")), headers));
    return "Artifact registered.";
  }
  if (event.submitter === element("models-events")) {
    if (!digest) throw new Error("Enter an artifact digest.");
    show("model-result", await request(`/v1/models/${encodeURIComponent(digest)}/audit`, { headers }));
    return "Lifecycle events loaded.";
  }
  if (event.submitter === element("models-versions")) {
    const results = await request("/v1/model-lifecycle/versions", { headers });
    show("model-result", results.length ? results : "No model cards submitted.");
    return "";
  }
  if (event.submitter === element("models-version-events")) {
    if (!digest) throw new Error("Enter an artifact digest.");
    const path = `/v1/model-lifecycle/versions/${encodeURIComponent(digest)}/events`;
    show("model-result", await request(path, { headers }));
    return "Model review history loaded.";
  }
  if (event.submitter === element("models-shadow")) {
    const results = await request("/v1/model-lifecycle/shadow", { headers });
    show("model-result", results.length ? results : "No shadow windows recorded.");
    return "";
  }
  const results = await request("/v1/models", { headers });
  show("model-result", results.length ? results : "No registered artifacts.");
  return "";
});

submit("model-card-form", "model-status", async () => {
  reset("model-result");
  if (value("operator-key")) operatorKey = value("operator-key");
  element("operator-key").value = "";
  const result = await post("/v1/model-lifecycle/versions", JSON.parse(value("model-card")),
    { "X-Operator-Key": operatorKey });
  element("model-digest").value = result.card.sha256;
  show("model-result", result);
  return "Model candidate submitted.";
});

submit("evaluation-form", "evaluation-status", async (event) => {
  reset("evaluation-result");
  if (event.submitter === element("evaluation-history")) {
    const history = await request("/v1/evaluations");
    show("evaluation-result", history.length ? history : "No evaluation runs.");
    return "";
  }
  const dataset = JSON.parse(value("evaluation-dataset"));
  const digest = value("evaluation-registered-digest").trim();
  const report = await post(digest ? `/v1/evaluations?registered_digest=${encodeURIComponent(digest)}` : "/v1/evaluations", dataset);
  show("evaluation-result", report);
  return "Evaluation saved.";
});

let datasetCursor = null;
let datasetGeneration = 0;
addEventListener("kavach-auth-changed", () => {
  datasetGeneration++;
  datasetCursor = null;
  element("dataset-list-next").disabled = true;
  element("evaluation-registered-digest").value = "";
  reset("dataset-list-result");
});
submit("dataset-registration-form", "dataset-registration-status", async () => {
  const generation = datasetGeneration;
  const registered = await post("/v1/evaluations/datasets", {
    dataset: JSON.parse(value("evaluation-dataset")),
    revision: value("dataset-revision"),
    license_url: value("dataset-license-url"),
    review_reference: value("dataset-review-reference"),
  });
  if (generation !== datasetGeneration) return "";
  element("evaluation-registered-digest").value = registered.provenance.dataset_sha256;
  show("dataset-list-result", registered);
  datasetCursor = null;
  element("dataset-list-next").disabled = true;
  return "Synthetic metadata registered; independent validation remains pending.";
});
submit("dataset-list-form", "dataset-list-status", async (event) => {
  const generation = datasetGeneration;
  reset("dataset-list-result");
  const query = new URLSearchParams({limit: "25"});
  if (event.submitter === element("dataset-list-next") && datasetCursor) query.set("cursor", datasetCursor);
  datasetCursor = null;
  element("dataset-list-next").disabled = true;
  const page = await request(`/v1/evaluations/datasets?${query}`);
  if (generation !== datasetGeneration) return "";
  datasetCursor = page.next_cursor;
  element("dataset-list-next").disabled = !datasetCursor;
  show("dataset-list-result", page.items.length ? page.items : "No registered datasets.");
  return `${page.items.length} registered datasets on this page.`;
});

submit("benchmark-form", "benchmark-status", async () => {
  for (const id of ["benchmark-summary", "benchmark-chart-panel", "benchmark-table", "benchmark-missing"]) {
    element(id).hidden = true;
  }
  const baseline = encodeURIComponent(value("baseline-run"));
  const candidate = encodeURIComponent(value("candidate-run"));
  const report = await request(`/v1/evaluations/${baseline}/compare/${candidate}`);
  const summary = element("benchmark-summary");
  summary.replaceChildren();
  for (const [label, text] of [
    ["Dataset type", report.dataset_kind],
    ["Compared metrics", report.changes.length],
    ["Regressions", report.regressions],
  ]) {
    const box = document.createElement("div");
    const title = document.createElement("dt");
    title.textContent = label;
    const count = document.createElement("dd");
    count.textContent = text;
    box.append(title, count);
    summary.append(box);
  }
  summary.hidden = false;
  const rows = element("benchmark-rows");
  const metric = element("benchmark-metric");
  rows.replaceChildren();
  metric.replaceChildren();
  for (const [index, measure] of report.changes.entries()) {
    const row = rows.insertRow();
    addText(row, measure.category);
    addText(row, measure.group);
    addText(row, measure.metric);
    addText(row, measure.baseline.toFixed(3));
    addText(row, measure.candidate.toFixed(3));
    addText(row, `${measure.delta.toFixed(3)}${measure.regression ? " · regression" : ""}`);
    const option = document.createElement("option");
    option.value = index;
    option.textContent = `${measure.category} / ${measure.group} / ${measure.metric}`;
    metric.append(option);
  }
  function selectMetric() {
    const measure = report.changes[Number(metric.value)];
    if (measure) chart("benchmark-chart", { Baseline: measure.baseline, Candidate: measure.candidate });
  }
  metric.onchange = selectMetric;
  selectMetric();
  element("benchmark-chart-panel").hidden = !report.changes.length;
  element("benchmark-table").hidden = !report.changes.length;
  const missing = element("benchmark-missing-list");
  missing.replaceChildren();
  for (const label of report.incomplete) {
    const item = document.createElement("li");
    item.textContent = label;
    missing.append(item);
  }
  element("benchmark-missing").hidden = !report.incomplete.length;
  return report.changes.length ? "Comparison loaded." : "No comparable measurements.";
});

const monitored = {
  kavach_moderation_decisions_total: "Text decisions",
  kavach_job_events_total: "Queue events",
  kavach_inference_limits_total: "Inference limits reached",
  api_request_duration_seconds_count: "Versioned HTTP responses",
  kavach_open_reviews: "Open reviews",
  kavach_decision_webhook_deliveries_total: "Webhook deliveries",
};
async function loadMetrics() {
  const output = element("metric-values");
  element("monitoring-status").textContent = "Reading metrics…";
  output.replaceChildren();
  try {
    const response = await fetch("/metrics/", { cache: "no-store" });
    if (!response.ok) throw new Error(`Metrics unavailable (${response.status}).`);
    const counts = new Map();
    for (const row of (await response.text()).split("\n")) {
      const match = /^([a-zA-Z_][\w]*)(?:\{[^}]*\})?\s+([\d.e+-]+)$/.exec(row);
      if (!match || !Object.hasOwn(monitored, match[1])) continue;
      const sample = Number(match[2]);
      if (Number.isFinite(sample)) counts.set(match[1], (counts.get(match[1]) || 0) + sample);
    }
    for (const [metric, count] of counts) {
      const group = document.createElement("div");
      const title = document.createElement("dt");
      title.textContent = monitored[metric];
      const value = document.createElement("dd");
      value.textContent = count.toLocaleString();
      group.append(title, value);
      output.append(group);
    }
    const snapshot = await request("/v1/operations");
    const queued = snapshot.queue.filter((job) => ["queued", "running"].includes(job.state));
    for (const [title, total] of [["Queued jobs", queued.filter((job) => job.state === "queued")],
                                  ["Running jobs", queued.filter((job) => job.state === "running")]]) {
      const group = document.createElement("div");
      const term = document.createElement("dt");
      term.textContent = title;
      const value = document.createElement("dd");
      value.textContent = total.reduce((sum, job) => sum + job.count, 0).toLocaleString();
      group.append(term, value);
      output.append(group);
    }
    element("monitoring-status").textContent = "Current backlog and cumulative service counters.";
  } catch (error) {
    element("monitoring-status").textContent = error.message;
  }
}
async function loadDriftHistory() {
  const rows = element("drift-rows");
  const history = element("drift-history");
  const status = element("drift-status");
  rows.replaceChildren();
  history.hidden = true;
  status.textContent = "Loading distribution checks…";
  try {
    const reports = await request("/v1/drift/reports");
    for (const report of reports) {
      const row = rows.insertRow();
      addText(row, report.model_revision);
      addText(row, report.distribution_shift_detected ? "Shift observed" : "No shift observed");
      addText(row, new Date(report.created_at * 1000).toLocaleString());
    }
    history.hidden = !reports.length;
    status.textContent = reports.length ? "" : "No distribution checks recorded.";
  } catch (error) {
    status.textContent = error.message;
  }
}
function refreshMonitoring() {
  return Promise.all([loadMetrics(), loadDriftHistory()]);
}
element("metric-refresh").addEventListener("click", refreshMonitoring);
element("connection").addEventListener("submit", () => {
  if (location.hash === "#decisions") refreshDecisions();
});
navigate();


let displayedDeployment = null;
let deploymentOperation = null;

function deploymentHeaders() {
  if (value("deployment-key")) operatorKey = value("deployment-key");
  element("deployment-key").value = "";
  return { "X-Operator-Key": operatorKey };
}

function displayFields(id, fields) {
  const target = element(id);
  target.replaceChildren();
  for (const [label, value] of fields) {
    const term = document.createElement("dt");
    term.textContent = label;
    const detail = document.createElement("dd");
    detail.textContent = value ?? "Unavailable";
    if (target.classList.contains("stats")) {
      const tile = document.createElement("div");
      tile.append(term, detail);
      target.append(tile);
    } else {
      target.append(term, detail);
    }
  }
}

function referenceField() {
  const required = ["bind_evaluation", "bind_approval"].includes(value("deployment-action"));
  element("deployment-reference-field").hidden = !required;
  element("deployment-reference").required = required;
  element("deployment-reference").disabled = !required;
  element("deployment-confirm").checked = false;
}
element("deployment-action").addEventListener("change", referenceField);

async function displayDeployment(id, headers) {
  displayedDeployment = null;
  element("deployment-detail").hidden = true;
  const path = `/v1/deployments/${encodeURIComponent(id)}`;
  const [item, health, events] = await Promise.all([
    request(path, { headers }), request(`${path}/health`, { headers }), request(`${path}/events`, { headers }),
  ]);
  if (health.revision !== item.revision || events.at(-1)?.event.revision !== item.revision) {
    throw new Error("Deployment changed while loading. Inspect it again.");
  }
  const metrics = health.observations;
  const total = metrics.scored + metrics.failed + metrics.inconclusive;
  const allocation = item.state === "SHADOW_ACTIVE" ? item.config.shadow_percent
    : item.state === "CANARY_ACTIVE" ? item.config.stages[item.stage] : 0;
  displayFields("deployment-stats", [
    ["State", item.state.replaceAll("_", " ")], ["Health", health.status], ["Advisory allocation", `${allocation}%`],
    ["Comparable samples", metrics.scored], ["Disagreements", metrics.disagreed],
    ["Mean candidate time", total ? `${(1000 * metrics.elapsed_seconds / total).toFixed(1)} ms` : null],
  ]);
  displayFields("deployment-provenance", [
    ["Deployment", item.id], ["Champion SHA-256", item.config.champion], ["Candidate SHA-256", item.config.candidate],
    ["Advisory approval", item.approval], ["Evaluation comparison", item.comparison], ["Revision", item.revision],
  ]);
  const reasons = element("deployment-health-reasons");
  reasons.replaceChildren();
  for (const reason of health.reasons) {
    const li = document.createElement("li");
    li.textContent = reason;
    reasons.append(li);
  }
  const options = element("deployment-action");
  options.replaceChildren(new Option("Choose an action", ""));
  for (const action of health.available_actions) options.add(new Option(action.replaceAll("_", " "), action));
  referenceField();
  element("deployment-action-form").hidden = !health.available_actions.length;
  const history = element("deployment-history");
  history.replaceChildren();
  for (const { event } of events) {
    const row = history.insertRow();
    addText(row, event.revision);
    addText(row, event.snapshot.state.replaceAll("_", " "));
    addText(row, event.transition.action.replaceAll("_", " "));
    addText(row, event.actor.principal);
  }
  displayedDeployment = item;
  element("deployment-detail").hidden = false;
}

async function listDeployments(headers, selected = "") {
  element("deployment-create").hidden = true;
  const [items, identity] = await Promise.all([
    request("/v1/deployments", { headers }), request("/v1/auth/whoami"),
  ]);
  element("deployment-create").hidden = !["administrator", "ml_engineer"].includes(identity.role);
  const select = element("deployment-id");
  select.replaceChildren(new Option("Choose a deployment", ""));
  for (const item of items) select.add(new Option(`${item.family} · ${item.config.environment} · ${item.id.slice(0, 8)}`, item.id));
  select.value = selected;
  return items.length;
}

submit("deployment-list-form", "deployment-status", async (event) => {
  const headers = deploymentHeaders();
  const id = value("deployment-id");
  if (event.submitter === element("deployment-open")) {
    if (!id) throw new Error("Choose a deployment.");
    await displayDeployment(id, headers);
    return "Deployment loaded.";
  }
  displayedDeployment = null;
  element("deployment-detail").hidden = true;
  const count = await listDeployments(headers, id);
  return count ? `${count} deployments found.` : "No deployments configured.";
});

submit("deployment-create-form", "deployment-status", async () => {
  const headers = deploymentHeaders();
  const item = await post("/v1/deployments", {
    champion: value("deployment-champion"), candidate: value("deployment-candidate"),
    environment: value("deployment-environment"), stages: value("deployment-stages").split(",").map(Number),
    shadow_percent: Number(value("deployment-shadow")), min_samples: Number(value("deployment-minimum")),
  }, headers);
  await listDeployments(headers, item.id);
  await displayDeployment(item.id, headers);
  element("deployment-create-form").reset();
  element("deployment-create").open = false;
  return "Deployment saved.";
});

submit("deployment-action-form", "deployment-status", async () => {
  const item = displayedDeployment;
  if (!item) throw new Error("Inspect a deployment first.");
  const action = value("deployment-action");
  const body = {
    expected_revision: item.revision, action, reason: value("deployment-reason"),
    reference: element("deployment-reference").required ? value("deployment-reference") : null,
  };
  const identity = JSON.stringify([item.id, body]);
  if (deploymentOperation?.identity !== identity) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const id = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    deploymentOperation = { identity, id };
  }
  const headers = deploymentHeaders();
  await post(`/v1/deployments/${item.id}/transitions`, { ...body, operation_id: deploymentOperation.id }, headers);
  deploymentOperation = null;
  element("deployment-action-form").reset();
  await displayDeployment(item.id, headers);
  return "Transition recorded.";
});

function decisionLink(id) {
  const link = document.createElement("a");
  link.href = "#provenance";
  link.textContent = id;
  link.addEventListener("click", () => {
    element("passport-id").value = id;
    element("passport-form").requestSubmit(element("passport-load"));
  });
  return link;
}

for (const [view, resource] of [["activity", "activity"], ["audit", "audit-timeline"]]) {
  let filters;
  let current;
  const next = element(`${view}-next`);
  const exportButton = element(`${view}-export`);
  const body = element(`${view}-rows`);
  const status = element(`${view}-status`);
  async function load(cursor) {
    const query = new URLSearchParams(filters);
    if (cursor) query.set("before", cursor);
    current = null;
    next.disabled = exportButton.disabled = true;
    body.replaceChildren();
    const result = await request(`/v1/${resource}?${query}`);
    for (const item of result.items) {
      const row = body.insertRow();
      addText(row, new Date(item.at * 1000).toLocaleString());
      if (view === "activity") {
        row.insertCell().append(decisionLink(item.id));
        addText(row, item.modalities.join(", "));
        addText(row, item.decision);
        addText(row, item.signature_status.replaceAll("_", " "));
      } else {
        addText(row, `${item.kind.replaceAll("_", " ")} · ${item.action.replaceAll("_", " ")}`);
        addText(row, item.resource);
        addText(row, item.actor ?? "Unavailable");
        addText(row, item.tenant ?? "Unavailable");
        addText(row, item.integrity.replaceAll("_", " "));
      }
    }
    current = result;
    next.disabled = !current.next_cursor;
    exportButton.disabled = !current.items.length;
    return result.items.length ? `${result.items.length} records displayed.` : "No matching records.";
  }
  submit(`${view}-form`, `${view}-status`, async (event) => {
    filters = new URLSearchParams();
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (!value) continue;
      const dateOnly = key === "start" || key === "end";
      if (dateOnly) {
        const boundary = new Date(`${value}T00:00:00`);
        if (key === "end") boundary.setDate(boundary.getDate() + 1);
        filters.set(key, String((boundary.getTime() - (key === "end" ? 1 : 0)) / 1000));
      } else {
        filters.set(key, value);
      }
    }
    return load();
  });
  next.addEventListener("click", async () => {
    if (!current?.next_cursor) return;
    status.textContent = "Working…";
    try {
      status.textContent = await load(current.next_cursor);
    } catch (error) {
      status.textContent = error.message;
    }
  });
  exportButton.addEventListener("click", () => {
    if (!current) return;
    exportJson(`kavach-${view}.json`, current.items);
  });
}

submit("integrations-form", "integrations-status", async () => {
  element("integrations-stats").replaceChildren();
  const rows = element("integrations-rows");
  rows.replaceChildren();
  const status = await request("/v1/integrations");
  displayFields("integrations-stats", [
    ["Decision webhook", status.webhook_configured ? "Configured" : "Unavailable"],
    ["Delivery worker", status.webhook_worker_enabled ? "Enabled" : "Unavailable"],
  ]);
  for (const item of status.deliveries) {
    const row = rows.insertRow();
    for (const entry of [item.id, item.status, item.attempts, new Date(item.available_at * 1000).toLocaleString()]) {
      addText(row, entry);
    }
  }
  return status.deliveries.length ? "Delivery history loaded." : "No delivery records visible.";
});


function graphStatus(graph) {
  return `Passport signature ${graph.signature_status.replaceAll("_", " ")}`;
}

function exportJson(filename, data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let exportedGraph;
submit("graph-form", "graph-status", async () => {
  const nodes = element("graph-nodes");
  nodes.replaceChildren();
  exportedGraph = null;
  element("graph-export").disabled = true;
  const id = encodeURIComponent(value("graph-id"));
  const graph = await request(`/v1/decisions/${id}/graph`);
  renderSafetyGraph(graph, nodes);
  exportedGraph = graph;
  element("graph-export").disabled = false;
  return graphStatus(graph);
});
element("graph-export").addEventListener("click", () => {
  if (exportedGraph) exportJson(`kavach-graph-${exportedGraph.decision_id}.json`, exportedGraph);
});


element("command-refresh").addEventListener("click", async () => {
  const button = element("command-refresh");
  button.disabled = true;
  const state = element("command-status");
  const activityStatus = element("command-activity-status");
  const rows = element("command-activity");
  state.textContent = activityStatus.textContent = "Working…";
  element("command-stats").replaceChildren();
  rows.replaceChildren();
  try {
    await Promise.all([
      request("/v1/operations").then((snapshot) => {
        const counts = Object.fromEntries(["queued", "running"].map((stage) => [
          stage, snapshot.queue.filter((job) => job.state === stage).reduce((total, job) => total + job.count, 0),
        ]));
        displayFields("command-stats", [
          ["Open reviews", snapshot.open_reviews], ["Queued jobs", counts.queued], ["Running jobs", counts.running],
          ["Text model", snapshot.models.text ? "Available" : "Unavailable"],
          ["Image model", snapshot.models.image ? "Available" : "Unavailable"],
          ["Speech model", snapshot.models.speech ? "Available" : "Unavailable"],
        ]);
        state.textContent = "";
      }).catch((error) => { state.textContent = error.message; }),
      request("/v1/activity?limit=5").then((page) => {
        for (const item of page.items) {
          const row = rows.insertRow();
          row.insertCell().append(decisionLink(item.id));
          addText(row, item.decision);
          addText(row, item.modalities.join(", "));
        }
        activityStatus.textContent = page.items.length ? "" : "No saved decisions.";
      }).catch((error) => { activityStatus.textContent = error.message; }),
    ]);
  } finally {
    button.disabled = false;
  }
});


function showSession(session) {
  displayFields("session-summary", [
    ["Tenant", session.tenant],
    ["Started", new Date(session.created_at * 1000).toLocaleString()],
    ["Expires", new Date(session.expires_at * 1000).toLocaleString()],
  ]);
}

submit("account-form", "account-status", async () => {
  element("account-summary").replaceChildren();
  const caller = await request("/v1/auth/whoami");
  displayFields("account-summary", [
    ["Tenant", caller.tenant], ["Identity", caller.principal], ["Role", caller.role],
    ["Credential", caller.credential_id || "Operator keyfile"],
    ["Scopes", caller.scopes ? caller.scopes.join(", ") || "Introspection only" : "Role permissions"],
  ]);
});

submit("session-form", "session-status", async () => {
  const input = element("session-key");
  const key = input.value;
  input.value = "";
  const session = await request("/v1/auth/sessions", { method: "POST", headers: { "X-API-Key": key } });
  apiKey = "";
  dispatchEvent(new Event("kavach-auth-changed"));
  element("account-summary").replaceChildren();
  showSession(session);
  await refresh();
  return "Browser session active.";
});

submit("session-actions", "session-status", async (event) => {
  const action = event.submitter.value;
  if (action === "logout") {
    await request("/v1/auth/sessions/current", { method: "DELETE", sessionOnly: true });
    dispatchEvent(new Event("kavach-auth-changed"));
    element("session-summary").replaceChildren();
    element("account-summary").replaceChildren();
    await refresh();
    return "Browser session ended.";
  }
  const rotate = action === "rotate";
  element("session-summary").replaceChildren();
  const session = await request(`/v1/auth/sessions/current${rotate ? "/rotate" : ""}`, {
    method: rotate ? "POST" : "GET", sessionOnly: true,
  });
  showSession(session);
  return rotate ? "Browser session rotated." : "Browser session active.";
});


submit("release-form", "release-status", async () => {
  for (const id of ["release-summary", "release-gates", "release-findings"]) element(id).replaceChildren();
  const report = await request("/v1/release-evidence");
  displayFields("release-summary", [
    ["Scanned image ID", report.image_id],
    ["Scan time", new Date(report.scan_created_at).toLocaleString()],
    ["CycloneDX version", report.sbom_spec], ["SBOM components", report.sbom_components],
    ["Image bytes", report.image_bytes.toLocaleString()], ["Runtime user", report.runtime_user],
    ["OS packages", report.os_package_count], ["Python packages", report.python_package_count],
    ["Blocking findings", report.blocker_count], ["Scanner-listed fixes", report.fix_count],
    ["Production eligibility", report.production_eligible ? "Eligible" : "Blocked"],
    ...Object.entries(report.severity_counts),
  ]);
  displayFields("release-gates", Object.entries(report.gates)
    .map(([key, state]) => [key.replaceAll("_", " "), state.replaceAll("_", " ")]));
  for (const finding of report.findings) {
    const row = element("release-findings").insertRow();
    for (const cell of [finding.id, finding.severity, finding.package, finding.installed,
                        finding.fixed_version || "Unavailable", finding.layer_index ?? "Unavailable"]) {
      addText(row, cell);
    }
  }
  return report.findings.length ? "Container evidence loaded. Release gates remain active." : "No scanner blockers in this image.";
});


submit("policy-approval-form", "policy-review-status", async (event) => {
  const policy = value("policy-review-id");
  const action = event.submitter.value;
  const path = `/v1/policies/${encodeURIComponent(policy)}/approval`;
  element("policy-review-summary").replaceChildren();
  const key = element("policy-operator");
  const operator = key.value;
  key.value = "";
  if (action !== "inspect" && !confirm(`Record this policy version as ${action}?`)) return;
  const result = action === "inspect" ? await request(path) : await post(path, { status: action }, { "X-Operator-Key": operator });
  if (!result) return "This version has no recorded decision.";
  displayFields("policy-review-summary", [
    ["Status", result.status], ["Reviewer", result.resolved_by],
    ["Recorded", new Date(result.resolved_at * 1000).toLocaleString()],
  ]);
  return action === "inspect" ? "Policy approval loaded." : "Policy approval decision recorded.";
});

submit("simulation-form", "simulation-status", async () => {
  const baseline = value("simulation-baseline");
  const candidate = value("simulation-candidate");
  const signals = value("simulation-signals").split(",").map((signal) => signal.trim()).filter(Boolean);
  const rows = element("simulation-rows");
  rows.replaceChildren();
  element("simulation-summary").replaceChildren();
  element("simulation-table").hidden = true;
  const [diff, previous, next] = await Promise.all([
    request(`/v1/policies/${encodeURIComponent(baseline)}/compare/${encodeURIComponent(candidate)}`),
    post("/v1/risk/assess", { signals, policy_id: baseline }),
    post("/v1/risk/assess", { signals, policy_id: candidate }),
  ]);
  displayFields("simulation-summary", [
    ["Baseline score", previous.score], ["Baseline priority", previous.priority],
    ["Candidate score", next.score], ["Candidate priority", next.priority],
    ["Escalation threshold change", diff.escalation_threshold_change],
  ]);
  const reported = new Set([...signals, ...Object.keys(diff.weight_changes)]);
  for (const signal of [...reported].sort()) {
    const row = rows.insertRow();
    for (const entry of [signal, diff.weight_changes[signal] || 0, previous.contributions[signal] || 0,
                         next.contributions[signal] || 0]) addText(row, entry);
  }
  element("simulation-table").hidden = !reported.size;
  return "Advisory simulation completed.";
});

submit("model-review-form", "model-review-status", async () => {
  reset("model-review-result");
  const action = value("model-review-action");
  if (!confirm("Record this model review decision?")) return;
  const response = await post(`/v1/model-lifecycle/versions/${encodeURIComponent(value("model-review-digest"))}/review`, {
    action, reason: value("model-review-reason").trim(), validity_days: Number(value("model-valid-days")),
  }, modelOperatorHeaders());
  show("model-review-result", response);
  return `Model review recorded · ${response.status.replaceAll("_", " ")}`;
});
