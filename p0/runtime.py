"""HTTP controls and request telemetry for the versioned API."""

import asyncio
import hmac
import os
import time

from prometheus_client import Histogram
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from authorization import AuthPolicy, Principal
from governor import MAX_BODY_BYTES
from identity import TOKEN_PREFIX, authenticate_managed
from sqlalchemy.exc import SQLAlchemyError

REQUEST_DURATION = Histogram(
    "api_request_duration_seconds",
    "Time to produce the response headers on a versioned API route.",
    ("route", "status"),
)


async def authenticate(state, token: str) -> Principal | None:
    policy: AuthPolicy | None = getattr(state, "auth_policy", None)
    if policy is None:
        return None
    principal = policy.authenticate(token)
    if principal is not None:
        return principal
    if state.settings.managed_identity and token.startswith(TOKEN_PREFIX) and len(token) == len(TOKEN_PREFIX) + 43:
        try:
            return await asyncio.to_thread(authenticate_managed, state.storage.engine, policy, token)
        except SQLAlchemyError:
            return None
    return None


class RuntimeMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()

        async def measure(response):
            if response["type"] == "http.response.start":
                headers = MutableHeaders(scope=response)
                headers["cache-control"] = "no-store"
                headers["x-content-type-options"] = "nosniff"
                headers["referrer-policy"] = "no-referrer"
                observe(response["status"])
            await send(response)

        def observe(code):
            route = scope.get("route")
            REQUEST_DURATION.labels(getattr(route, "path", "unmatched"), str(code)).observe(
                time.perf_counter() - started
            )

        role_policy: AuthPolicy | None = getattr(scope["app"].state, "auth_policy", None)
        supplied = Headers(scope=scope).get("x-api-key", "")
        key = os.getenv("API_KEY", "") if role_policy is None else ""
        principal = await authenticate(scope["app"].state, supplied)
        if (role_policy is not None and principal is None) or (
            key and not hmac.compare_digest(key.encode(), supplied.encode())
        ):
            await JSONResponse({"detail": "Invalid API key"}, status_code=401)(scope, receive, measure)
            return
        if principal is not None:
            if not principal.allows(scope["method"], scope["path"]):
                await JSONResponse({"detail": "Insufficient permissions"}, status_code=403)(
                    scope, receive, measure,
                )
                return
            scope.setdefault("state", {})["principal"] = principal

        governor = getattr(scope["app"].state, "governor", None)
        if governor is None or scope["path"].rstrip("/") == "/v1/resources/budget":
            # Keep the keyfile-only control plane reachable during quota exhaustion.
            await self.dispatch(scope, receive, measure, observe, MAX_BODY_BYTES)
            return

        async def quota_response(quota, retry_after):
            await JSONResponse({"detail": "Tenant quota exhausted", "quota": quota},
                               status_code=429, headers={"Retry-After": str(retry_after)})(scope, receive, measure)

        active = governor.reserve()
        if active is None:
            await quota_response("request_concurrency", 1)
            return
        try:
            try:
                admission = await asyncio.to_thread(governor.admit, active)
            except SQLAlchemyError:
                await JSONResponse({"detail": "Resource accounting unavailable"}, status_code=503)(
                    scope, receive, measure,
                )
                return
            if admission.denied is not None:
                await quota_response(admission.denied, admission.retry_after)
                return
            max_bytes = admission.budget.media_body_bytes if scope["path"].startswith("/v1/media/") else MAX_BODY_BYTES
            await self.dispatch(scope, receive, measure, observe, max_bytes)
        finally:
            governor.release()

    async def dispatch(self, scope, receive, send, observe, max_bytes):
        status = None

        async def response(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > max_bytes:
                await JSONResponse({"detail": "Request body too large"}, status_code=413)(
                    scope, receive, response
                )
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break

        pending = True

        async def replay():
            nonlocal pending
            if pending:
                pending = False
                return {"type": "http.request", "body": bytes(body)}
            return await receive()

        try:
            await self.app(scope, replay, response)
        except Exception:
            if status is None:
                observe(500)
            raise


def configure_runtime(app):
    app.add_middleware(RuntimeMiddleware)
