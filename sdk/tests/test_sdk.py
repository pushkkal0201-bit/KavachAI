import json

import httpx
import pytest

from kavachai import KavachClient
from kavachai.smoke import exercise


def test_supports_authenticated_moderation_and_job_smoke():
    ident = "a" * 32
    observed = []

    def server(request):
        observed.append((request.method, request.url.path))
        assert request.headers["X-API-Key"] == "fixture"
        if request.url.path == "/ready":
            return httpx.Response(200, json={"checks": {"database": "ok"}})
        if request.url.path == "/v1/moderate":
            assert json.loads(request.content)["text"]
            return httpx.Response(200, json={"decision": "REVIEW"})
        if request.url.path == "/v1/jobs":
            return httpx.Response(202, json={"id": ident})
        if request.url.path.endswith("/cancel"):
            return httpx.Response(204)
        return httpx.Response(200, json={"status": "succeeded"})

    with KavachClient("http://test.local", "fixture", transport=httpx.MockTransport(server)) as client:
        assert exercise(client) == {
            "checks": {"database": "ok"}, "moderation": "REVIEW", "job": "succeeded",
        }
        client.cancel_job(ident)
        with pytest.raises(ValueError, match="job identifier"):
            client.retry_job("../invalid")
    assert observed[-1] == ("POST", f"/v1/jobs/{ident}/cancel")


def test_managed_identity_sdk_contract_and_path_validation():
    seen = []

    def server(request):
        seen.append((request.method, request.url.path))
        assert request.headers["X-API-Key"] == "fixture"
        if request.url.path.endswith("/credentials"):
            assert json.loads(request.content)["scopes"] == ["jobs:read"]
            return httpx.Response(201, json={"id": "a" * 32, "token": "one-time"})
        if request.method == "DELETE":
            return httpx.Response(204)
        assert request.url.params["active"] == "false"
        return httpx.Response(200, json=[])

    with KavachClient("https://fixture.invalid", "fixture", transport=httpx.MockTransport(server)) as client:
        assert client.list_users(active=False) == []
        issued = client.issue_credential("fixture-user", "short-lived", 60, ["jobs:read"])
        assert issued["token"] == "one-time"
        client.revoke_credential(issued["id"])
        with pytest.raises(ValueError, match="managed user identifier"):
            client.get_user("../unsafe")
    assert seen == [
        ("GET", "/v1/identity/users"), ("POST", "/v1/identity/users/fixture-user/credentials"),
        ("DELETE", "/v1/identity/credentials/" + "a" * 32),
    ]


def test_live_managed_identity_sdk():
    import os
    from uuid import uuid4

    url = os.getenv("KAVACH_SDK_IDENTITY_URL")
    admin = os.getenv("KAVACH_SDK_IDENTITY_KEY")
    if not url or not admin:
        pytest.skip("Live managed-identity service is optional")
    principal = f"python-{uuid4().hex}"
    with KavachClient(url, admin) as operator:
        assert operator.tenant_overview()["tenant"]
        try:
            operator.create_user(principal, "developer")
            assert operator.list_users(search=principal)[0]["principal"] == principal
            issued = operator.issue_credential(principal, "Identity test", 120, ["jobs:read"])
            with KavachClient(url, issued["token"]) as limited:
                assert limited.whoami()["scopes"] == ["jobs:read"]
                with pytest.raises(httpx.HTTPStatusError) as denied:
                    limited.moderate("Garden")
                assert denied.value.response.status_code == 403
                replacement = operator.rotate_credential(issued["id"], "Replacement", 120)
                assert replacement["scopes"] == ["jobs:read"]
                with pytest.raises(httpx.HTTPStatusError) as revoked:
                    limited.whoami()
                assert revoked.value.response.status_code == 401
                operator.revoke_credential(replacement["id"])
            assert operator.audit_timeline(kind="identity")["items"]
        finally:
            operator.set_user_status(principal, False)


def test_paginated_review_sdk_contract():
    ident = "a" * 32
    seen = []

    def server(request):
        seen.append((request.method, request.url.path))
        assert request.headers["X-API-Key"] == "fixture"
        if request.url.path.endswith("/page"):
            assert request.url.params["cursor"] == "1.0," + ident
            assert request.url.params["category"] == "privacy"
            assert request.url.params["status"] == "rejected"
            return httpx.Response(200, json={"items": [], "next_cursor": None})
        if request.url.path.endswith("/resolve"):
            assert json.loads(request.content) == {"status": "rejected", "reason_code": "insufficient_evidence"}
            return httpx.Response(200, json={"id": ident, "status": "rejected"})
        return httpx.Response(200, json=[])

    with KavachClient("https://fixture.invalid", "fixture", transport=httpx.MockTransport(server)) as client:
        assert client.list_reviews(status="rejected", category="privacy", cursor="1.0," + ident)["items"] == []
        assert client.resolve_review(ident, "rejected", "insufficient_evidence")["status"] == "rejected"
        assert client.review_history(ident) == []
        with pytest.raises(ValueError):
            client.review_history("../unsafe")
    assert seen == [("GET", "/v1/reviews/page"), ("POST", f"/v1/reviews/{ident}/resolve"),
                    ("GET", f"/v1/reviews/{ident}/events")]
