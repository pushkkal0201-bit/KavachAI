"""Persist hourly shadow comparison aggregates."""

import sqlalchemy as sa
from alembic import op

revision = "0016_shadow_metrics"
down_revision = "0015_model_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shadow_metrics",
        sa.Column("candidate", sa.String(64), primary_key=True),
        sa.Column("primary", sa.String(64), primary_key=True),
        sa.Column("hour", sa.Integer, primary_key=True),
        sa.Column("scored", sa.Integer, nullable=False),
        sa.Column("disagreed", sa.Integer, nullable=False),
        sa.Column("inconclusive", sa.Integer, nullable=False),
        sa.Column("failed", sa.Integer, nullable=False),
        sa.Column("elapsed_seconds", sa.Float, nullable=False),
    )
    op.create_index("ix_shadow_metrics_hour", "shadow_metrics", ["hour"])


def downgrade() -> None:
    op.drop_table("shadow_metrics")
