"""Permissions carried by managed API credentials."""

from typing import Literal

Scope = Literal[
    "moderation:read", "moderation:execute", "media:read", "media:process",
    "jobs:read", "jobs:create", "jobs:cancel", "jobs:retry",
    "passports:create", "passports:read", "passports:replay", "graph:read",
    "reviews:read", "reviews:write", "policies:read", "policies:create",
    "policies:simulate", "policies:approve", "policies:activate",
    "models:read", "models:register", "models:approve", "evaluations:read", "evaluations:run",
    "deployments:read", "deployments:manage", "drift:read", "drift:manage",
    "audit:read", "audit:export", "credentials:manage", "tenants:manage",
    "integrations:read", "integrations:manage", "privacy:read", "privacy:process",
    "privacy:delete", "guardrails:approve", "operations:read", "release:read",
]

# Format 1 was published by migration 0020. Retain its exact resource boundary.
LEGACY_RESOURCES = frozenset({
    "moderate", "classify", "jobs", "media", "privacy", "guardrails", "decisions",
    "reviews", "policies", "risk", "models", "model-lifecycle", "deployments",
    "evaluations", "drift", "operations", "activity", "audit-timeline", "integrations",
})
LEGACY_SCOPE_NAMES = frozenset(f"{resource}:{action}" for resource in LEGACY_RESOURCES for action in ("read", "write"))


def legacy_allows(scopes: tuple[str, ...], method: str, path: str) -> bool:
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "v1" or method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        return False
    action = "read" if method == "GET" else "write"
    return f"{parts[1]}:{action}" in scopes


# Each rule follows the existing role check. Missing rules deny managed access.
RESOURCE_SCOPES: dict[str, dict[str, Scope]] = {
    "moderate": {"POST": "moderation:execute"},
    "classify": {"POST": "moderation:execute"},
    "activity": {"GET": "moderation:read"},
    "audit-timeline": {"GET": "audit:read"},
    "release-evidence": {"GET": "release:read"},
    "integrations": {"GET": "integrations:read"},
    "jobs": {"GET": "jobs:read", "POST": "jobs:create"},
    "media": {"GET": "media:read", "POST": "media:process"},
    "decisions": {"GET": "passports:read", "POST": "passports:create"},
    "reviews": {"GET": "reviews:read", "POST": "reviews:write"},
    "policies": {"GET": "policies:read", "POST": "policies:create"},
    "risk": {"POST": "policies:simulate"},
    "models": {"GET": "models:read", "POST": "models:register", "PUT": "models:register"},
    "model-lifecycle": {"GET": "models:read", "POST": "models:register"},
    "evaluations": {"GET": "evaluations:read", "POST": "evaluations:run"},
    "deployments": {"GET": "deployments:read", "POST": "deployments:manage"},
    "drift": {"GET": "drift:read", "POST": "drift:manage"},
    "operations": {"GET": "operations:read"},
    "privacy": {"GET": "privacy:read", "POST": "privacy:process", "DELETE": "privacy:delete"},
    "guardrails": {"GET": "moderation:read", "POST": "moderation:execute"},
}

ACTION_SCOPES: dict[tuple[str, str, str], Scope] = {
    ("jobs", "POST", "cancel"): "jobs:cancel",
    ("jobs", "POST", "retry"): "jobs:retry",
    ("media", "POST", "cancel"): "jobs:cancel",
    ("media", "POST", "retry"): "jobs:retry",
    ("decisions", "GET", "graph"): "graph:read",
    ("decisions", "POST", "replay"): "passports:replay",
    ("policies", "POST", "approval"): "policies:approve",
    ("policies", "PUT", "activate"): "policies:activate",
    ("models", "GET", "audit"): "audit:read",
    ("model-lifecycle", "POST", "review"): "models:approve",
    ("model-lifecycle", "POST", "comparisons"): "evaluations:run",
    ("guardrails", "POST", "approval"): "guardrails:approve",
}

ROLE_SCOPES: dict[str, frozenset[Scope]] = {
    "developer": frozenset({
        "moderation:read", "moderation:execute", "media:read", "media:process",
        "jobs:read", "jobs:create", "jobs:cancel", "jobs:retry", "passports:create",
        "passports:read", "passports:replay", "graph:read", "integrations:read",
        "privacy:read", "privacy:process", "privacy:delete",
    }),
    "reviewer": frozenset({
        "moderation:read", "media:read", "passports:read", "passports:replay",
        "graph:read", "reviews:read", "reviews:write", "policies:read",
    }),
    "policy_manager": frozenset({"policies:read", "policies:create", "policies:simulate", "policies:activate"}),
    "ml_engineer": frozenset({
        "models:read", "models:register", "models:approve", "audit:read", "audit:export",
        "evaluations:read", "evaluations:run", "deployments:read", "deployments:manage",
        "drift:read", "drift:manage", "operations:read",
    }),
    "auditor": frozenset({
        "moderation:read", "passports:read", "graph:read", "models:read", "deployments:read",
        "reviews:read", "evaluations:read", "drift:read", "operations:read", "policies:read",
        "audit:read", "audit:export", "integrations:read", "release:read",
    }),
}


def required_scope(method: str, path: str) -> Scope | None:
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "v1":
        return None
    resource = parts[1]
    if resource == "evaluations" and method == "GET" and len(parts) == 5 and parts[3] == "export":
        return "audit:export"
    if len(parts) >= 4:
        action = ACTION_SCOPES.get((resource, method, parts[-1]))
        if action is not None:
            return action
    return RESOURCE_SCOPES.get(resource, {}).get(method)
