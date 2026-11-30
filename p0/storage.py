from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import JSON, Column, DateTime, Float, Index, Integer, MetaData, String, Table, Text, create_engine, select, text
from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.exc import SQLAlchemyError
from redis.exceptions import RedisError

from config import Settings

metadata = MetaData()
service_metadata = Table(
    "service_metadata", metadata,
    Column("key", String(100), primary_key=True),
    Column("value", String(512), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP")),
)


class Storage:
    def __init__(self, settings: Settings) -> None:
        url = settings.database_url.get_secret_value()
        timeout = {"timeout": 2} if url.startswith("sqlite:") else {
            "connect_timeout": 2, "options": "-c statement_timeout=2000 -c lock_timeout=1500",
        }
        self.engine = create_engine(url, pool_pre_ping=True, connect_args=timeout, hide_parameters=True)
        self.redis_configured = settings.redis_url is not None
        self.redis: Redis | None = None
        if settings.redis_url:
            try:
                self.redis = Redis.from_url(
                    settings.redis_url.get_secret_value(),
                    socket_connect_timeout=0.25, socket_timeout=0.25, retry=Retry(NoBackoff(), 0),
                )
            except (RedisError, ValueError):
                pass

    def checks(self) -> dict[str, str]:
        checks = {"database": "ok", "redis": "unavailable" if self.redis_configured else "disabled"}
        try:
            with self.engine.connect() as connection:
                connection.execute(select(jobs.c.kind).limit(0))
                connection.execute(select(drift_references.c.id).limit(0))
                connection.execute(select(drift_reports.c.id).limit(0))
                connection.execute(select(policy_approvals.c.policy_id).limit(0))
                connection.execute(select(decision_idempotency.c.key).limit(0))
                connection.execute(select(webhook_deliveries.c.id).limit(0))
                connection.execute(select(evaluation_runs.c.id).limit(0))
                connection.execute(select(guardrail_events.c.id).limit(0))
                connection.execute(select(privacy_reports.c.id).limit(0))
                connection.execute(select(image_observations.c.id).limit(0))
                connection.execute(select(decisions.c.id).limit(0))
                connection.execute(select(artifact_audit.c.id).limit(0))
                connection.execute(select(model_versions.c.sha256).limit(0))
                connection.execute(select(model_version_events.c.id).limit(0))
                connection.execute(select(shadow_metrics.c.hour).limit(0))
                connection.execute(select(deployments.c.id).limit(0))
                connection.execute(select(deployment_events.c.revision).limit(0))
                connection.execute(select(review_resolution_events.c.review_id).limit(0))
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


jobs = Table(
    "moderation_jobs", metadata,
    Column("id", String(32), primary_key=True),
    Column("status", String(16), nullable=False),
    Column("payload", Text),
    Column("kind", String(16), nullable=False, server_default="text"),
    Column("result", JSON),
    Column("attempts", Integer, nullable=False),
    Column("available_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("lease_token", String(32)),
    Column("lease_until", Float),
    Column("issuer_credential_id", String(32)),
    Index("ix_jobs_available", "status", "available_at"),
    Index("ix_jobs_kind_available", "kind", "status", "available_at"),
    Index("ix_jobs_expiry", "expires_at"),
)


reviews = Table(
    "human_reviews", metadata,
    Column("id", String(32), primary_key=True),
    Column("content_ref", String(36), nullable=False),
    Column("category", String(32), nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("resolved_at", Float),
    Index("ix_reviews_open", "status", "created_at"),
)


policies = Table(
    "review_policies", metadata,
    Column("id", String(32), primary_key=True),
    Column("spec", JSON, nullable=False),
    Column("created_by", String(64)),
    Column("created_tenant", String(64)),
    Column("created_at", Float, nullable=False),
)


artifacts = Table(
    "model_artifacts", metadata,
    Column("sha256", String(64), primary_key=True),
    Column("manifest", JSON, nullable=False),
    Column("status", String(16), nullable=False),
)
artifact_audit = Table(
    "model_artifact_audit", metadata,
    Column("id", String(32), primary_key=True),
    Column("sha256", String(64), nullable=False, index=True),
    Column("event", JSON, nullable=False),
    Column("signature", String(64), nullable=False),
)


decisions = Table(
    "moderation_decisions", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("record", JSON, nullable=False),
    Index("ix_decisions_created", "created_at", "id"),
)


image_observations = Table(
    "image_observations", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("perceptual_hash", String(16), nullable=False),
    Column("report", JSON, nullable=False),
    Index("ix_image_observations_created", "created_at", "id"),
)


privacy_reports = Table(
    "privacy_reports", metadata,
    Column("id", String(32), primary_key=True),
    Column("expires_at", Float, nullable=False, index=True),
    Column("report", JSON, nullable=False),
)


guardrail_events = Table(
    "guardrail_events", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("approval", String(16), nullable=False),
    Column("binding", String(64)),
    Column("report", JSON, nullable=False),
)


evaluation_datasets = Table(
    "evaluation_datasets", metadata,
    Column("digest", String(64), primary_key=True),
    Column("record", JSON, nullable=False),
)


evaluation_runs = Table(
    "evaluation_runs", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("report", JSON, nullable=False),
    Index("ix_evaluation_runs_created", "created_at", "id"),
)


decision_idempotency = Table(
    "decision_idempotency", metadata,
    Column("key", String(64), primary_key=True),
    Column("payload_digest", String(64), nullable=False),
    Column("decision_id", String(32), nullable=False),
    Column("expires_at", Float, nullable=False, index=True),
)

webhook_deliveries = Table(
    "webhook_deliveries", metadata,
    Column("id", String(32), primary_key=True),
    Column("destination", String(64), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("status", String(16), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("available_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False, index=True),
    Column("lease_token", String(32)),
    Index("ix_webhook_available", "status", "available_at"),
)


policy_approvals = Table(
    "policy_approvals", metadata,
    Column("policy_id", String(32), primary_key=True),
    Column("status", String(16), nullable=False),
    Column("resolved_at", Float, nullable=False),
    Column("resolved_by", String(64), nullable=False),
)


drift_references = Table(
    "drift_references", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("window", JSON, nullable=False),
)

drift_reports = Table(
    "drift_reports", metadata,
    Column("id", String(32), primary_key=True),
    Column("reference_id", String(32), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("report", JSON, nullable=False),
    Index("ix_drift_reports_reference", "reference_id", "created_at"),
)


model_versions = Table(
    "model_versions", metadata,
    Column("sha256", String(64), ForeignKey("model_artifacts.sha256"), primary_key=True),
    Column("family", String(64), nullable=False),
    Column("revision", String(128), nullable=False),
    Column("card", JSON, nullable=False),
    Column("submitter", String(64), nullable=False),
    Column("state", String(16), nullable=False),
    Column("expires_at", Float),
    UniqueConstraint("family", "revision", name="uq_model_family_revision"),
)

model_version_events = Table(
    "model_version_events", metadata,
    Column("id", String(32), primary_key=True),
    Column("sha256", String(64), ForeignKey("model_versions.sha256"), nullable=False),
    Column("event", JSON, nullable=False),
    Column("signature", String(64), nullable=False),
    Index("ix_model_version_events_sha256", "sha256"),
)


shadow_metrics = Table(
    "shadow_metrics", metadata,
    Column("candidate", String(64), primary_key=True),
    Column("primary", String(64), primary_key=True),
    Column("hour", Integer, primary_key=True),
    Column("scored", Integer, nullable=False),
    Column("disagreed", Integer, nullable=False),
    Column("inconclusive", Integer, nullable=False),
    Column("failed", Integer, nullable=False),
    Column("elapsed_seconds", Float, nullable=False),
    Index("ix_shadow_metrics_hour", "hour"),
)


deployments = Table(
    "deployments", metadata,
    Column("id", String(32), primary_key=True),
    Column("tenant", String(64), nullable=False),
    Column("champion", String(64), ForeignKey("model_versions.sha256"), nullable=False),
    Column("candidate", String(64), ForeignKey("model_versions.sha256"), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("metrics", JSON, nullable=False),
    UniqueConstraint("champion", "candidate", name="uq_deployment_runtime_pair"),
)

deployment_events = Table(
    "deployment_events", metadata,
    Column("deployment_id", String(32), ForeignKey("deployments.id"), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("operation_id", String(32), nullable=False),
    Column("event", JSON, nullable=False),
    Column("signature", String(64), nullable=False),
)


review_resolution_events = Table(
    "review_resolution_events", metadata,
    Column("review_id", String(32), ForeignKey("human_reviews.id"), primary_key=True),
    Column("tenant", String(64)),
    Column("event", JSON, nullable=False),
)


managed_identities = Table(
    "managed_identities", metadata,
    Column("principal", String(64), primary_key=True),
    Column("role", String(32), nullable=False),
    Column("active", Integer, nullable=False),
    Column("role_revision", Integer, nullable=False, server_default="0"),
)

managed_credentials = Table(
    "managed_credentials", metadata,
    Column("id", String(32), primary_key=True),
    Column("principal", String(64), ForeignKey("managed_identities.principal"), nullable=False),
    Column("digest", String(64), nullable=False, unique=True),
    Column("name", String(80), nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("revoked_at", Float),
    Column("scopes", JSON(none_as_null=True)),
    Column("scope_version", Integer, nullable=False, server_default="1"),
)

identity_events = Table(
    "identity_events", metadata,
    Column("id", String(32), primary_key=True),
    Column("occurred_at", Float, nullable=False),
    Column("event", JSON, nullable=False),
)

identity_role_changes = Table(
    "identity_role_changes", metadata,
    Column("id", String(32), primary_key=True),
    Column("created_at", Float, nullable=False),
    Column("record", JSON, nullable=False),
)

resource_governor = Table(
    "resource_governor", metadata,
    Column("id", Integer, primary_key=True),
    Column("budget", JSON, nullable=False),
    Column("window", Integer, nullable=False),
    Column("accepted", Integer, nullable=False),
    Column("rejected", Integer, nullable=False),
)

browser_sessions = Table(
    "browser_sessions", metadata,
    Column("id", String(32), primary_key=True),
    Column("tenant", String(64), nullable=False),
    Column("credential_id", String(32), nullable=False),
    Column("digest", String(64), nullable=False, unique=True),
    Column("csrf_digest", String(64), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Index("ix_browser_sessions_expiry", "expires_at"),
    Index("ix_browser_sessions_issuer", "credential_id"),
)
