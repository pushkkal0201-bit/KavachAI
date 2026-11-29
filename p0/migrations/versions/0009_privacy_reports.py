"""Store expiring privacy summaries without submitted values."""

import sqlalchemy as sa
from alembic import op

revision = "0009_privacy_reports"
down_revision = "0008_image_observations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "privacy_reports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("expires_at", sa.Float, nullable=False),
        sa.Column("report", sa.JSON, nullable=False),
    )
    op.create_index("ix_privacy_reports_expires_at", "privacy_reports", ["expires_at"])


def downgrade() -> None:
    op.drop_table("privacy_reports")
