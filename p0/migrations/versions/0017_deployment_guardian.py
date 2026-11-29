"""Persist advisory deployment state and signed transitions."""

import sqlalchemy as sa
from alembic import op

revision = "0017_deployment_guardian"
down_revision = "0016_shadow_metrics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "deployments",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("tenant", sa.String(64), nullable=False),
        sa.Column("champion", sa.String(64), sa.ForeignKey("model_versions.sha256"), nullable=False),
        sa.Column("candidate", sa.String(64), sa.ForeignKey("model_versions.sha256"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.UniqueConstraint("champion", "candidate", name="uq_deployment_runtime_pair"),
    )
    op.create_table(
        "deployment_events",
        sa.Column("deployment_id", sa.String(32), sa.ForeignKey("deployments.id"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("operation_id", sa.String(32), nullable=False),
        sa.Column("event", sa.JSON(), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("deployment_events")
    op.drop_table("deployments")
