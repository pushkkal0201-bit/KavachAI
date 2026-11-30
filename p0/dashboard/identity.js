"use strict";

const identityApi = "/v1/identity";
const sessionsApi = "/v1/auth/sessions";
const budgetApi = "/v1/resources/budget";
let managedRoles;
let directoryQuery;
let directoryCursor;
let identityUser;
let rotatingCredential;

const humanize = (text) => text.replaceAll("_", " ");
const eventTime = (seconds) => new Date(seconds * 1000).toLocaleString();

function identityAction(cell, label, handler, status) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.textContent = label;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await handler();
    } catch (error) {
      element(status).textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  cell.append(button);
}

function fillRoles(id, initial, excluded) {
  const select = element(id);
  select.replaceChildren();
  if (initial) select.add(new Option(initial, ""));
  for (const role of Object.keys(managedRoles)) {
    if (role !== excluded) select.add(new Option(humanize(role), role));
  }
}

async function loadManagedRoles() {
  if (managedRoles) return;
  const result = await request(`${identityApi}/metadata`);
  managedRoles = result.roles;
  fillRoles("identity-filter-role", "All roles");
  fillRoles("identity-new-role", "Choose role");
}

function showIdentityEvents(id, events) {
  const entries = events.map((event) => {
    const item = document.createElement("li");
    item.textContent = `${eventTime(event.occurred_at)} · ${humanize(event.action)} · ${event.target} · ${event.actor.principal}`;
    return item;
  });
  element(id).replaceChildren(...entries);
}

submit("identity-overview", "identity-overview-status", async () => {
  element("identity-metrics").replaceChildren();
  element("identity-recent").replaceChildren();
  const [tenant, events] = await Promise.all([
    request(`${identityApi}/overview`), request(`${identityApi}/events`), loadManagedRoles(),
  ]);
  displayFields("identity-metrics", [
    ["Tenant", tenant.tenant], ["Database profile", tenant.database], ["Redis", tenant.redis],
    ["Job worker", tenant.job_worker ? "Enabled" : "Disabled"],
    ["Active users", tenant.active_users], ["Credentials", tenant.credentials],
    ["Active credentials", tenant.active_credentials], ["Active sessions", tenant.active_sessions],
    ["Browser sessions", tenant.browser_sessions ? "Enabled" : "Disabled"],
    ["Role approval", tenant.role_approval_required ? "Required" : "Optional"],
    ["Resource Governor", tenant.resource_governor ? "Enabled" : "Disabled"],
  ]);
  showIdentityEvents("identity-recent", events.slice(0, 5));
  return events.length ? "" : "No administrative events.";
});

async function loadDirectory(after) {
  const body = element("identity-users");
  body.replaceChildren();
  element("identity-next").disabled = true;
  const query = new URLSearchParams(directoryQuery);
  query.set("limit", "26");
  if (after) query.set("after", after);
  const users = await request(`${identityApi}/users?${query}`);
  const page = users.slice(0, 25);
  for (const user of page) {
    const row = body.insertRow();
    addText(row, user.principal);
    addText(row, humanize(user.role));
    addText(row, user.active ? "Active" : "Inactive");
    identityAction(row.insertCell(), `Inspect ${user.principal}`, () => loadIdentityUser(user.principal, true),
                   "identity-directory-status");
  }
  directoryCursor = users.length > 25 ? page.at(-1).principal : undefined;
  element("identity-next").disabled = !directoryCursor;
  return page.length ? `${page.length} users displayed.` : "No matching users.";
}

submit("identity-directory", "identity-directory-status", async (event) => {
  const filters = new FormData(event.currentTarget);
  await loadManagedRoles();
  directoryQuery = [...filters].filter(([, value]) => value);
  return loadDirectory();
});

element("identity-next").addEventListener("click", async () => {
  const status = element("identity-directory-status");
  try {
    status.textContent = await loadDirectory(directoryCursor);
  } catch (error) {
    status.textContent = error.message;
  }
});

submit("identity-create", "identity-create-status", async (event) => {
  const user = await post(`${identityApi}/users`, {
    principal: value("identity-new-principal"), role: value("identity-new-role"),
  });
  event.target.reset();
  await loadIdentityUser(user.principal, true);
  element("identity-directory-status").textContent = await loadDirectory();
  return "Managed user created.";
});

function clearKeyDisplay() {
  element("identity-secret").hidden = true;
  element("identity-key").textContent = "";
}
element("identity-key-dismiss").addEventListener("click", clearKeyDisplay);
addEventListener("hashchange", clearKeyDisplay);

function renderCredentialForm(credential) {
  rotatingCredential = credential;
  clearKeyDisplay();
  const allowed = credential ? credential.scopes || [] : managedRoles[identityUser.role];
  const scopeOptions = element("identity-scopes");
  scopeOptions.replaceChildren();
  for (const scope of allowed) {
    const label = document.createElement("label");
    label.className = "checkbox";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = "scope";
    input.value = scope;
    input.checked = Boolean(credential);
    label.append(input, scope);
    scopeOptions.append(label);
  }
  element("identity-credential-name").value = credential?.name || "";
  element("identity-credential-submit").textContent = credential ? "Rotate credential" : "Issue credential";
  element("identity-rotation-cancel").hidden = !credential;
  element("identity-credential-form").hidden = !identityUser.active;
}
element("identity-rotation-cancel").addEventListener("click", () => renderCredentialForm());

function showCredentialInventory(credentials) {
  const rows = element("identity-credentials");
  rows.replaceChildren();
  if (!credentials.length) addText(rows.insertRow(), "No credentials.");
  for (const credential of credentials) {
    const row = rows.insertRow();
    const status = credential.revoked_at ? "Revoked" : credential.expires_at * 1000 <= Date.now() ? "Expired" : "Active";
    addText(row, `${credential.name} · ${credential.id}`);
    addText(row, credential.scopes?.join(", ") || "Introspection only");
    addText(row, eventTime(credential.expires_at));
    addText(row, status);
    const actions = row.insertCell();
    if (status !== "Revoked" && identityUser.active) {
      identityAction(actions, "Select for rotation", async () => {
        renderCredentialForm(credential);
        element("identity-credential-name").focus();
      }, "identity-credential-status");
      identityAction(actions, "Revoke credential", async () => {
        if (!confirm(`Revoke ${credential.name} and invalidate its sessions?`)) return;
        await request(`${identityApi}/credentials/${credential.id}`, { method: "DELETE" });
        await loadIdentityUser(identityUser.principal);
        element("identity-credential-status").textContent = "Credential revoked.";
      }, "identity-credential-status");
    }
  }
}

async function loadIdentityUser(principal, focus = false) {
  const userPath = `${identityApi}/users/${encodeURIComponent(principal)}`;
  const [user, credentials, events] = await Promise.all([
    request(userPath), request(`${userPath}/credentials`),
    request(`${identityApi}/events?principal=${encodeURIComponent(principal)}`), loadManagedRoles(),
  ]);
  identityUser = user;
  element("identity-detail").hidden = false;
  element("identity-detail-title").textContent = user.principal;
  displayFields("identity-user-summary", [
    ["Role", humanize(user.role)], ["Status", user.active ? "Active" : "Inactive"],
  ]);
  element("identity-toggle").textContent = user.active ? "Deactivate user" : "Activate user";
  fillRoles("identity-proposed-role", "Choose role", user.role);
  renderCredentialForm();
  showCredentialInventory(credentials);
  showIdentityEvents("identity-user-events", events);
  if (focus) element("identity-detail-title").focus();
}

element("identity-toggle").addEventListener("click", async () => {
  const button = element("identity-toggle");
  const status = element("identity-detail-status");
  const user = identityUser;
  if (user.active && !confirm(`Deactivate ${user.principal} and revoke its credentials?`)) return;
  button.disabled = true;
  try {
    await request(`${identityApi}/users/${encodeURIComponent(user.principal)}/status`, {
      method: "PUT", body: JSON.stringify({ active: !user.active }),
    });
    await loadIdentityUser(user.principal);
    element("identity-directory-status").textContent = await loadDirectory();
    status.textContent = user.active ? "User deactivated." : "User activated.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

submit("identity-role-request", "identity-role-status", async () => {
  const principal = identityUser.principal;
  if (!confirm(`Request a role change for ${principal}? Applying the change revokes its credentials.`)) return;
  const record = await post(`${identityApi}/users/${encodeURIComponent(principal)}/role-changes`, {
    role: value("identity-proposed-role"), reason: value("identity-reason"),
  });
  await loadIdentityUser(principal);
  return record.status === "pending" ? "Role change awaits independent approval." : "Role change applied.";
});

submit("identity-credential-form", "identity-credential-status", async (event) => {
  const principal = identityUser.principal;
  const credential = rotatingCredential;
  if (credential && !confirm(`Rotate ${credential.name} and immediately revoke the current key?`)) return;
  clearKeyDisplay();
  const path = credential ? `${identityApi}/credentials/${credential.id}/rotate`
    : `${identityApi}/users/${encodeURIComponent(principal)}/credentials`;
  const result = await post(path, {
    name: value("identity-credential-name"), lifetime_seconds: Number(value("identity-credential-lifetime")),
    scopes: new FormData(event.currentTarget).getAll("scope"),
  });
  renderCredentialForm();
  element("identity-key").textContent = result.token;
  element("identity-secret").hidden = false;
  const records = await request(`${identityApi}/users/${encodeURIComponent(principal)}/credentials`);
  showCredentialInventory(records);
  return credential ? "Credential rotated." : "Credential issued.";
});

async function loadApprovals() {
  const rows = element("identity-approvals");
  rows.replaceChildren();
  const [records, actor] = await Promise.all([request(`${identityApi}/role-changes`), request("/v1/auth/whoami")]);
  for (const record of records) {
    const row = rows.insertRow();
    const action = record.action;
    const open = ["pending", "approved"].includes(record.status);
    const expired = open && action.expires_at * 1000 <= Date.now();
    addText(row, action.principal);
    addText(row, `${humanize(action.current_role)} → ${humanize(action.proposed_role)}`);
    addText(row, action.requester);
    addText(row, record.reviewer || "—");
    addText(row, humanize(action.reason));
    addText(row, eventTime(action.expires_at));
    addText(row, expired ? "Expired" : humanize(record.status));
    const actions = row.insertCell();
    const own = actor.principal === action.requester;
    const available = own ? (record.status === "approved" ? ["execute", "cancel"] : ["cancel"])
      : record.status === "pending" ? ["approve", "reject"] : [];
    if (open && !expired) {
      for (const transition of available) {
        identityAction(actions, transition[0].toUpperCase() + transition.slice(1), async () => {
          if (!confirm(`${transition[0].toUpperCase() + transition.slice(1)} role change for ${action.principal}?`)) return;
          await post(`${identityApi}/role-changes/${record.id}/${transition}`, { request_digest: record.request_digest });
          element("identity-approvals-status").textContent = await loadApprovals();
        }, "identity-approvals-status");
      }
    }
  }
  return records.length ? `${records.length} requests displayed.` : "No role change requests.";
}
submit("identity-approvals-form", "identity-approvals-status", loadApprovals);

async function loadSessionInventory() {
  const rows = element("identity-sessions");
  rows.replaceChildren();
  const records = await request(sessionsApi);
  for (const record of records) {
    const row = rows.insertRow();
    addText(row, record.id);
    addText(row, record.credential_id);
    addText(row, eventTime(record.created_at));
    addText(row, eventTime(record.expires_at));
    identityAction(row.insertCell(), "Terminate session", async () => {
      if (!confirm(`Terminate session ${record.id}?`)) return;
      await request(`${sessionsApi}/${record.id}`, { method: "DELETE" });
      element("identity-sessions-status").textContent = await loadSessionInventory();
    }, "identity-sessions-status");
  }
  return records.length ? `${records.length} sessions displayed.` : "No active sessions.";
}
submit("identity-sessions-form", "identity-sessions-status", loadSessionInventory);

async function loadIdentityBudget() {
  const form = element("identity-budget-write");
  form.hidden = true;
  element("identity-usage").replaceChildren();
  element("identity-utilization").replaceChildren();
  element("identity-utilization").hidden = true;
  const usage = await request(budgetApi);
  for (const [field, maximum] of Object.entries(usage.budget)) form.elements.namedItem(field).value = maximum;
  displayFields("identity-usage", [
    ["Window start", eventTime(usage.window_started_at)], ["Admitted requests", usage.accepted_requests],
    ["Admission denials", usage.rejected_requests], ["Pending jobs", usage.pending_jobs],
    ["Active jobs", usage.active_jobs], ["Active inference", usage.active_inference], ["Completed jobs", usage.completed_jobs], ["Failed jobs", usage.failed_jobs],
    ["Pending webhooks", usage.pending_webhooks], ["Retained webhooks", usage.retained_webhooks],
  ]);
  chart("identity-utilization", {
    "Request budget": Math.min(1, usage.accepted_requests / usage.budget.requests_per_minute),
    "Pending job budget": Math.min(1, usage.pending_jobs / usage.budget.pending_jobs),
    "Active job budget": Math.min(1, usage.active_jobs / usage.budget.active_jobs),
    "Inference budget": Math.min(1, usage.active_inference / usage.budget.inference_concurrency),
    "Webhook queue budget": Math.min(1, usage.pending_webhooks / usage.budget.pending_webhooks),
    "Webhook retention budget": Math.min(1, usage.retained_webhooks / usage.budget.retained_webhooks),
  });
  form.hidden = false;
}

submit("identity-budget-read", "identity-budget-status", loadIdentityBudget);
submit("identity-budget-write", "identity-budget-status", async (event) => {
  const budget = Object.fromEntries([...new FormData(event.currentTarget)].map(([field, value]) => [field, Number(value)]));
  await request(budgetApi, { method: "PUT", body: JSON.stringify(budget) });
  await loadIdentityBudget();
  return "Resource budget saved.";
});

addEventListener("kavach-auth-changed", () => {
  managedRoles = directoryQuery = directoryCursor = identityUser = rotatingCredential = undefined;
  clearKeyDisplay();
  element("identity-detail").hidden = true;
  element("identity-next").disabled = true;
  element("identity-budget-write").hidden = true;
  for (const id of ["identity-metrics", "identity-recent", "identity-users", "identity-approvals",
                    "identity-sessions", "identity-usage", "identity-utilization"]) {
    element(id).replaceChildren();
  }
});
