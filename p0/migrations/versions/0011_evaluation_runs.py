"""Save evaluation summaries and measured latency."""

import sqlalchemy as sa
from alembic import op

revision = "0011_evaluation_runs"
down_revision = "0010_guardrail_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("report", sa.JSON, nullable=False),
    )
    op.create_index("ix_evaluation_runs_created", "evaluation_runs", ["created_at", "id"])


def downgrade() -> None:
    op.drop_table("evaluation_runs")
