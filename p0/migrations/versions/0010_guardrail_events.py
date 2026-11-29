"""Record privacy-minimized guardrail events and single-use approvals."""

import sqlalchemy as sa
from alembic import op

revision = "0010_guardrail_events"
down_revision = "0009_privacy_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guardrail_events",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("approval", sa.String(16), nullable=False),
        sa.Column("binding", sa.String(64)),
        sa.Column("report", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("guardrail_events")
