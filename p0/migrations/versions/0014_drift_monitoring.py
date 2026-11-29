"""Persist bounded numeric reference windows and aggregate drift reports."""

import sqlalchemy as sa
from alembic import op

revision = "0014_drift_monitoring"
down_revision = "0013_policy_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drift_references",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("window", sa.JSON, nullable=False),
    )
    op.create_table(
        "drift_reports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("reference_id", sa.String(32), nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("report", sa.JSON, nullable=False),
    )
    op.create_index("ix_drift_reports_reference", "drift_reports", ["reference_id", "created_at"])


def downgrade() -> None:
    op.drop_table("drift_reports")
    op.drop_table("drift_references")
