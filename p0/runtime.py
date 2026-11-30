"""HTTP controls and request telemetry for the versioned API."""

import asyncio
import hmac
import os
import time

from prometheus_client import Histogram
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from authorization import AuthPolicy, permitted
from identity import TOKEN_PREFIX, AuthenticatedIdentity, authenticate_managed
from sqlalchemy.exc import SQLAlchemyError

MAX_BODY_BYTES = 8 * 1024 * 1024
REQUEST_DURATION = Histogram(
    "api_request_duration_seconds",
    "Time to produce the response headers on a versioned API route.",
    ("route", "status"),
)


async def authenticate(state, token: str) -> AuthenticatedIdentity | None:
    policy: AuthPolicy | None = getattr(state, "auth_policy", None)
    if policy is None:
        return None
    principal = policy.authenticate(token)
    if principal is not None:
        return AuthenticatedIdentity(principal)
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
        status = None

        async def measure(response):
            nonlocal status
            if response["type"] == "http.response.start":
                headers = MutableHeaders(scope=response)
                headers["cache-control"] = "no-store"
                headers["x-content-type-options"] = "nosniff"
                headers["referrer-policy"] = "no-referrer"
                status = response["status"]
                observe(status)
            await send(response)

        def observe(code):
            route = scope.get("route")
            REQUEST_DURATION.labels(getattr(route, "path", "unmatched"), str(code)).observe(
                time.perf_counter() - started
            )

        role_policy: AuthPolicy | None = getattr(scope["app"].state, "auth_policy", None)
        supplied = Headers(scope=scope).get("x-api-key", "")
        key = os.getenv("API_KEY", "") if role_policy is None else ""
        authenticated = await authenticate(scope["app"].state, supplied)
        if (role_policy is not None and authenticated is None) or (
            key and not hmac.compare_digest(key.encode(), supplied.encode())
        ):
            await JSONResponse({"detail": "Invalid API key"}, status_code=401)(scope, receive, measure)
            return
        if authenticated is not None:
            principal = authenticated.principal
            if not permitted(principal.role, scope["method"], scope["path"]) or not authenticated.allows(scope["method"], scope["path"]):
                await JSONResponse({"detail": "Insufficient role permissions"}, status_code=403)(
                    scope, receive, measure,
                )
                return
            scope.setdefault("state", {})["principal"] = principal

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                await JSONResponse({"detail": "Request body too large"}, status_code=413)(
                    scope, receive, measure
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
            await self.app(scope, replay, measure)
        except Exception:
            if status is None:
                observe(500)
            raise


def configure_runtime(app):
    app.add_middleware(RuntimeMiddleware)
