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
