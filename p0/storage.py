from redis import Redis
from sqlalchemy import Column, DateTime, MetaData, String, Table, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from config import Settings

metadata = MetaData()
Table(
    "service_metadata", metadata,
    Column("key", String(100), primary_key=True),
    Column("value", String(512), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)


class Storage:
    def __init__(self, settings: Settings) -> None:
        url = settings.database_url.get_secret_value()
        timeout = {"timeout": 2} if url.startswith("sqlite:") else {"connect_timeout": 2}
        self.engine = create_engine(url, pool_pre_ping=True, connect_args=timeout)
        self.redis = (
            Redis.from_url(settings.redis_url.get_secret_value(), socket_connect_timeout=2, socket_timeout=2)
            if settings.redis_url else None
        )

    def checks(self) -> dict[str, str]:
        checks = {"database": "ok", "redis": "disabled"}
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1 FROM service_metadata WHERE 1=0"))
        except SQLAlchemyError:
            checks["database"] = "unavailable"
        if self.redis is not None:
            try:
                checks["redis"] = "ok" if self.redis.ping() else "unavailable"
            except RedisError:
                checks["redis"] = "unavailable"
        return checks

    def close(self) -> None:
        self.engine.dispose()
        if self.redis is not None:
            self.redis.close()
