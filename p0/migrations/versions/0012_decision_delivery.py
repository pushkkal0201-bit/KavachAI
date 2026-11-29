"""Persist decision idempotency and webhook deliveries."""

import sqlalchemy as sa
from alembic import op

revision = "0012_decision_delivery"
down_revision = "0011_evaluation_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decision_idempotency",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("decision_id", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.Float, nullable=False),
    )
    op.create_index("ix_decision_idempotency_expires_at", "decision_idempotency", ["expires_at"])
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("destination", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("available_at", sa.Float, nullable=False),
        sa.Column("expires_at", sa.Float, nullable=False),
        sa.Column("lease_token", sa.String(32)),
    )
    op.create_index("ix_webhook_available", "webhook_deliveries", ["status", "available_at"])
    op.create_index("ix_webhook_deliveries_expires_at", "webhook_deliveries", ["expires_at"])
    op.bulk_insert(
        sa.table("service_metadata", sa.column("key"), sa.column("value")),
        [{"key": "decision_delivery_lock", "value": "1"}],
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM service_metadata WHERE key = 'decision_delivery_lock'"))
    op.drop_table("webhook_deliveries")
    op.drop_table("decision_idempotency")
