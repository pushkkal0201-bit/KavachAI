"""Record the provenance of new human review resolutions."""

import sqlalchemy as sa
from alembic import op

revision = "0018_review_provenance"
down_revision = "0017_deployment_guardian"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_resolution_events",
        sa.Column("review_id", sa.String(32), sa.ForeignKey("human_reviews.id"), primary_key=True),
        sa.Column("tenant", sa.String(64)),
        sa.Column("event", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("review_resolution_events")
