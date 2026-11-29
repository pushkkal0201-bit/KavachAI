"""Add persistent human review records without raw submitted text."""

import sqlalchemy as sa
from alembic import op

revision = "0003_human_reviews"
down_revision = "0002_moderation_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "human_reviews",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("content_ref", sa.String(36), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("resolved_at", sa.Float),
    )
    op.create_index("ix_reviews_open", "human_reviews", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("human_reviews")
