"""Store immutable review-priority policy versions and an active pointer."""

import sqlalchemy as sa
from alembic import op

revision = "0004_review_policies"
down_revision = "0003_human_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_policies",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("spec", sa.JSON, nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
    )
    op.execute("INSERT INTO service_metadata (key, value) VALUES ('active_review_policy', '')")


def downgrade() -> None:
    op.execute("DELETE FROM service_metadata WHERE key = 'active_review_policy'")
    op.drop_table("review_policies")
