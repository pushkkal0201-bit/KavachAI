"""Attribute newly created policy versions to a named tenant actor."""

import sqlalchemy as sa
from alembic import op

revision = "0026_policy_attribution"
down_revision = "0025_browser_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("review_policies", sa.Column("created_by", sa.String(64)))
    op.add_column("review_policies", sa.Column("created_tenant", sa.String(64)))


def downgrade() -> None:
    with op.batch_alter_table("review_policies") as table:
        table.drop_column("created_tenant")
        table.drop_column("created_by")
