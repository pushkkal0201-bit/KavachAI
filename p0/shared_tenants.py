"""Optional shared API process with one pre-bound database per tenant."""

from contextlib import AsyncExitStack, asynccontextmanager
from os import environ
from urllib.parse import unquote, urlsplit
from pathlib import Path

from fastapi import FastAPI
from pydantic import SecretStr, TypeAdapter
from redis.exceptions import RedisError
from sqlalchemy.engine import make_url
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from config import Settings
from main import app as single_app, lifespan
from runtime import authenticate, browser_session, configure_runtime


def build_shared_api(configurations: list[Settings]) -> FastAPI:
    """Reject ambiguous routing and operate only on databases with an established owner."""
    if not 1 <= len(configurations) <= 8:
        raise ValueError("Configure between one and eight isolated tenants")
    files = set()
    children = []
    for settings in configurations:
        url = make_url(settings.database_url.get_secret_value())
        if not settings.role_keyfile:
            raise ValueError("Shared tenants require named API credentials")
        if settings.redis_url:
            redis_url = urlsplit(settings.redis_url.get_secret_value())
            if not (redis_url.hostname and redis_url.username and unquote(redis_url.username) != "default"
                    and redis_url.password and not redis_url.query and settings.cache_secret
                    and settings.model_version):
                raise ValueError("Shared Redis requires a named ACL user, private endpoint and cache configuration")
        if url.drivername == "sqlite":
            if not url.database or url.query or not Path(url.database).is_absolute():
                raise ValueError("Each SQLite tenant requires an absolute database path")
            file = Path(url.database).resolve(strict=True)
            stat = file.stat()
            identity = (stat.st_dev, stat.st_ino)
            if not file.is_file() or identity in files:
                raise ValueError("Tenant databases must be regular, distinct files")
            files.add(identity)
            url = url.set(database=str(file))
        elif url.drivername != "postgresql+psycopg" or not (
            url.host and url.database and url.username and url.password and not url.query
        ):
            raise ValueError("Expected an explicit PostgreSQL host, database and role or a separate SQLite file")
        child = FastAPI(title="KavachAI", docs_url=None, redoc_url=None, openapi_url=None)
        child.state.require_bound = True
        child.state.configured_settings = settings.model_copy(update={
            "database_url": SecretStr(url.render_as_string(hide_password=False)),
        })
        child.router.routes.extend(single_app.router.routes)
        child.exception_handlers.update(single_app.exception_handlers)
        configure_runtime(child)
        children.append(child)

    @asynccontextmanager
    async def start(_app: FastAPI):
        async with AsyncExitStack() as stack:
            tenants: set[str] = set()
            credentials: set[str] = set()
            redis_instances: set[str] = set()
            for child in children:
                await stack.enter_async_context(lifespan(child))
                policy = child.state.auth_policy
                digests = {entry.sha256 for entry in policy.credentials}
                if policy.tenant in tenants or credentials & digests:
                    raise RuntimeError("Tenant identity and credential digests must be unique")
                tenants.add(policy.tenant)
                credentials.update(digests)
                if child.state.storage.checks()["database"] != "ok":
                    raise RuntimeError("Every tenant database must be migrated")
                if child.state.settings.redis_url:
                    client = child.state.storage.redis
                    try:
                        identity = client.info("server").get("run_id") if client is not None else None
                    except RedisError:
                        raise RuntimeError("Unable to verify configured Redis instance") from None
                    if not identity or identity in redis_instances:
                        raise RuntimeError("Shared tenants require distinct Redis instances")
                    redis_instances.add(identity)
            yield

    async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            await JSONResponse({"detail": "Not found"}, status_code=404)(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if "x-api-key" in headers:
            token = headers["x-api-key"]
            matched = [child for child in children if await authenticate(child.state, token) is not None]
        else:
            matched = [child for child in children if await browser_session(child.state, scope) is not None]
        if len(matched) == 1:
            await matched[0](scope, receive, send)
            return
        await JSONResponse({"detail": "Invalid API key"}, status_code=401,
                           headers={"Cache-Control": "no-store"})(scope, receive, send)

    gateway = FastAPI(title="KavachAI shared API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=start)
    gateway.mount("/", dispatch)
    return gateway


def create_app() -> FastAPI:
    """Load the operator-protected JSON configuration for uvicorn's factory mode."""
    with Path(environ["KAVACH_SHARED_SETTINGS_FILE"]).open("rb") as stream:
        document = stream.read(262145)
    if len(document) > 262144:
        raise ValueError("Shared settings file exceeds the size limit")
    return build_shared_api(TypeAdapter(list[Settings]).validate_json(document))
