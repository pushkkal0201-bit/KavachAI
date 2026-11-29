"""Optional shared API process with one pre-bound SQLite database per tenant."""

from contextlib import AsyncExitStack, asynccontextmanager
from os import environ
from pathlib import Path

from fastapi import FastAPI
from pydantic import SecretStr, TypeAdapter
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from authorization import TENANT
from config import Settings
from main import app as single_app, lifespan
from runtime import configure_runtime
from storage import service_metadata


def build_shared_api(configurations: list[Settings]) -> FastAPI:
    """Reject ambiguous routing and operate only on databases with an established owner."""
    if not 1 <= len(configurations) <= 8:
        raise ValueError("Configure between one and eight isolated tenants")
    files = set()
    children = []
    for settings in configurations:
        url = make_url(settings.database_url.get_secret_value())
        if (not settings.role_keyfile or settings.redis_url or url.drivername != "sqlite"
                or not url.database or url.query or not Path(url.database).is_absolute()):
            raise ValueError("Each tenant requires named credentials and a separate absolute SQLite path")
        file = Path(url.database).resolve(strict=True)
        stat = file.stat()
        identity = (stat.st_dev, stat.st_ino)
        if not file.is_file() or identity in files:
            raise ValueError("Tenant databases must be regular, distinct files")
        files.add(identity)
        engine = create_engine(url.set(database=str(file)), hide_parameters=True)
        try:
            with engine.connect() as conn:
                if not conn.scalar(select(service_metadata.c.value).where(service_metadata.c.key == TENANT)):
                    raise ValueError("Tenant database requires an existing owner binding")
        finally:
            engine.dispose()
        child = FastAPI(title="KavachAI", docs_url=None, redoc_url=None, openapi_url=None)
        child.state.configured_settings = settings.model_copy(update={
            "database_url": SecretStr(url.set(database=str(file)).render_as_string()),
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
            yield

    async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            await JSONResponse({"detail": "Not found"}, status_code=404)(scope, receive, send)
            return
        token = Headers(scope=scope).get("x-api-key", "")
        for child in children:
            if child.state.auth_policy.authenticate(token) is not None:
                await child(scope, receive, send)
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
