"""Persist minimized synthetic dataset provenance."""

import sqlalchemy as sa
from alembic import op

revision = "0027_evaluation_datasets"
down_revision = "0026_policy_attribution"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evaluation_datasets",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("record", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("evaluation_datasets")
