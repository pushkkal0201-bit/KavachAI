"""Persist advisory decision passports for historical replay."""

import sqlalchemy as sa
from alembic import op

revision = "0007_decision_passports"
down_revision = "0006_job_kind"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "moderation_decisions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("record", sa.JSON, nullable=False),
    )
    op.create_index("ix_decisions_created", "moderation_decisions", ["created_at", "id"])


def downgrade() -> None:
    op.drop_table("moderation_decisions")
