"""Synchronous client for the KavachAI HTTP API."""
import re
from types import TracebackType
from typing import Any, Literal, Self

import httpx


ManagedRole = Literal["ml_engineer", "reviewer", "developer", "policy_manager", "auditor"]
RoleReason = Literal["assignment", "least_privilege", "incident_response", "correction"]
RoleTransition = Literal["approve", "reject", "cancel", "execute"]


class KavachClient:
    def __init__(
        self, base_url: str, api_key: str | None = None, *, timeout: float = 10,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url, headers=headers, timeout=timeout, transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **options: Any) -> Any:
        response = self._client.request(method, path, **options)
        response.raise_for_status()
        return response.json() if response.content else None

    def readiness(self) -> dict:
        return self._request("GET", "/ready")

    def moderate(self, text: str) -> dict:
        return self._request("POST", "/v1/moderate", json={"text": text})

    def submit_job(self, text: str) -> str:
        return self._request("POST", "/v1/jobs", json={"text": text})["id"]

    def job_status(self, ident: str) -> dict:
        return self._request("GET", self._job_path(ident))

    def cancel_job(self, ident: str) -> None:
        self._request("POST", self._job_path(ident) + "/cancel")

    def retry_job(self, ident: str) -> None:
        self._request("POST", self._job_path(ident) + "/retry")

    def whoami(self) -> dict:
        return self._request("GET", "/v1/auth/whoami")

    def tenant_overview(self) -> dict:
        return self._request("GET", "/v1/identity/overview")

    def identity_roles(self) -> dict:
        return self._request("GET", "/v1/identity/metadata")["roles"]

    def list_users(
        self, *, search: str | None = None, role: ManagedRole | None = None,
        active: bool | None = None, after: str | None = None, limit: int = 25,
    ) -> list[dict]:
        params = {"search": search, "role": role, "active": active, "after": after, "limit": limit}
        return self._request("GET", "/v1/identity/users", params={k: v for k, v in params.items() if v is not None})

    def create_user(self, principal: str, role: ManagedRole) -> dict:
        return self._request("POST", "/v1/identity/users", json={"principal": principal, "role": role})

    def get_user(self, principal: str) -> dict:
        return self._request("GET", self._user_path(principal))

    def set_user_status(self, principal: str, active: bool) -> dict:
        return self._request("PUT", self._user_path(principal) + "/status", json={"active": active})

    def list_credentials(self, principal: str) -> list[dict]:
        return self._request("GET", self._user_path(principal) + "/credentials")

    def issue_credential(self, principal: str, name: str, lifetime_seconds: int, scopes: list[str]) -> dict:
        return self._request("POST", self._user_path(principal) + "/credentials", json={
            "name": name, "lifetime_seconds": lifetime_seconds, "scopes": scopes,
        })

    def rotate_credential(
        self, ident: str, name: str, lifetime_seconds: int, scopes: list[str] | None = None,
    ) -> dict:
        payload: dict[str, Any] = {"name": name, "lifetime_seconds": lifetime_seconds}
        if scopes is not None:
            payload["scopes"] = scopes
        return self._request("POST", f"/v1/identity/credentials/{self._resource_id(ident)}/rotate", json=payload)

    def revoke_credential(self, ident: str) -> None:
        self._request("DELETE", f"/v1/identity/credentials/{self._resource_id(ident)}")

    def request_role_change(self, principal: str, role: ManagedRole, reason: RoleReason) -> dict:
        return self._request("POST", self._user_path(principal) + "/role-changes", json={"role": role, "reason": reason})

    def list_role_changes(self) -> list[dict]:
        return self._request("GET", "/v1/identity/role-changes")

    def transition_role_change(self, ident: str, transition: RoleTransition, request_digest: str) -> dict:
        if transition not in {"approve", "reject", "cancel", "execute"}:
            raise ValueError("Unknown role-change transition")
        return self._request("POST", f"/v1/identity/role-changes/{self._resource_id(ident)}/{transition}",
                             json={"request_digest": request_digest})

    def list_sessions(self) -> list[dict]:
        return self._request("GET", "/v1/auth/sessions")

    def revoke_session(self, ident: str) -> None:
        self._request("DELETE", f"/v1/auth/sessions/{self._resource_id(ident)}")

    def resource_usage(self) -> dict:
        return self._request("GET", "/v1/resources/budget")

    def set_resource_budget(self, **limits: int) -> dict:
        return self._request("PUT", "/v1/resources/budget", json=limits)

    def list_reviews(
        self, *, status: Literal["open", "approved", "rejected", "all"] = "open",
        category: Literal["moderation", "guardrail", "privacy", "appeal"] | None = None,
        order: Literal["oldest", "newest"] = "oldest", limit: int = 25,
        cursor: str | None = None,
    ) -> dict:
        params = {"status": status, "category": category, "order": order, "limit": limit, "cursor": cursor}
        return self._request("GET", "/v1/reviews/page", params={k: v for k, v in params.items() if v is not None})

    def review_history(self, ident: str) -> list[dict]:
        return self._request("GET", f"/v1/reviews/{self._resource_id(ident)}/events")

    def resolve_review(
        self, ident: str, status: Literal["approved", "rejected"],
        reason_code: Literal["policy_applies", "policy_does_not_apply", "insufficient_evidence", "other"] | None = None,
    ) -> dict:
        return self._request("POST", f"/v1/reviews/{self._resource_id(ident)}/resolve",
                             json={"status": status, "reason_code": reason_code})

    def activity(self, **filters: Any) -> dict:
        return self._request("GET", "/v1/activity", params=filters)

    def audit_timeline(self, **filters: Any) -> dict:
        return self._request("GET", "/v1/audit-timeline", params=filters)

    def release_evidence(self) -> dict:
        return self._request("GET", "/v1/release-evidence")

    def create_decision(self, assessment: dict, *, idempotency_key: str | None = None) -> dict:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._request("POST", "/v1/decisions", json=assessment, headers=headers)

    def get_decision(self, ident: str) -> dict:
        return self._request("GET", f"/v1/decisions/{self._resource_id(ident)}")

    def replay_decision(self, ident: str) -> dict:
        return self._request("POST", f"/v1/decisions/{self._resource_id(ident)}/replay")

    def verify_decision(self, ident: str) -> dict:
        return self._request("GET", f"/v1/decisions/{self._resource_id(ident)}/verify")

    def safety_graph(self, ident: str) -> dict:
        return self._request("GET", f"/v1/decisions/{self._resource_id(ident)}/graph")

    def evaluate(self, dataset: dict) -> dict:
        return self._request("POST", "/v1/evaluations", json=dataset)

    def list_evaluations(self) -> list[dict]:
        return self._request("GET", "/v1/evaluations")

    def compare_evaluations(self, baseline: str, candidate: str) -> dict:
        return self._request("GET", f"/v1/evaluations/{self._resource_id(baseline)}/compare/{self._resource_id(candidate)}")

    def list_model_versions(self, operator_key: str, *, family: str | None = None) -> list[dict]:
        return self._request("GET", "/v1/model-lifecycle/versions", headers={"X-Operator-Key": operator_key},
                             params={"family": family} if family is not None else None)

    def register_model_artifact(self, manifest: dict, operator_key: str) -> dict:
        return self._request("POST", "/v1/models", headers={"X-Operator-Key": operator_key}, json=manifest)

    def submit_model_version(self, card: dict, operator_key: str) -> dict:
        return self._request("POST", "/v1/model-lifecycle/versions", headers={"X-Operator-Key": operator_key}, json=card)

    def review_model_version(self, digest: str, decision: dict, operator_key: str) -> dict:
        if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("Expected a lowercase SHA-256 digest")
        return self._request("POST", f"/v1/model-lifecycle/versions/{digest}/review",
                             headers={"X-Operator-Key": operator_key}, json=decision)

    def list_deployments(self, operator_key: str) -> list[dict]:
        return self._request("GET", "/v1/deployments", headers={"X-Operator-Key": operator_key})

    def create_deployment(self, configuration: dict, operator_key: str) -> dict:
        return self._request("POST", "/v1/deployments", headers={"X-Operator-Key": operator_key}, json=configuration)

    def deployment_health(self, ident: str, operator_key: str) -> dict:
        return self._request("GET", f"/v1/deployments/{self._resource_id(ident)}/health",
                             headers={"X-Operator-Key": operator_key})

    def transition_deployment(self, ident: str, transition: dict, operator_key: str) -> dict:
        return self._request("POST", f"/v1/deployments/{self._resource_id(ident)}/transitions",
                             headers={"X-Operator-Key": operator_key}, json=transition)

    @staticmethod
    def _resource_id(ident: str) -> str:
        if re.fullmatch(r"[0-9a-f]{32}", ident) is None:
            raise ValueError("Expected a 32-character resource identifier")
        return ident

    @staticmethod
    def _user_path(principal: str) -> str:
        if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", principal) is None:
            raise ValueError("Invalid managed user identifier")
        return f"/v1/identity/users/{principal}"

    @staticmethod
    def _job_path(ident: str) -> str:
        if len(ident) != 32 or any(character not in "0123456789abcdef" for character in ident):
            raise ValueError("Expected a 32-character job identifier")
        return f"/v1/jobs/{ident}"
