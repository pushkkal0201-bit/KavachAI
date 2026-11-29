"""Persist approval decisions for immutable review policy versions."""

import sqlalchemy as sa
from alembic import op

revision = "0013_policy_approvals"
down_revision = "0012_decision_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "policy_approvals",
        sa.Column("policy_id", sa.String(32), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("resolved_at", sa.Float, nullable=False),
        sa.Column("resolved_by", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("policy_approvals")
