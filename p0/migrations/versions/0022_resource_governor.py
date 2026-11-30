"""Add a bounded tenant budget and request window per database."""

import sqlalchemy as sa
from alembic import op

revision = "0022_resource_governor"
down_revision = "0021_role_changes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    budgets = op.create_table(
        "resource_governor",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("budget", sa.JSON(), nullable=False),
        sa.Column("window", sa.Integer(), nullable=False),
        sa.Column("accepted", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1"),
    )
    op.bulk_insert(budgets, [{"id": 1, "budget": {}, "window": 0, "accepted": 0, "rejected": 0}])


def downgrade() -> None:
    op.drop_table("resource_governor")
