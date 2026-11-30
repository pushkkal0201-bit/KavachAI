"""Store reviewable managed role changes."""

import sqlalchemy as sa
from alembic import op

revision = "0021_role_changes"
down_revision = "0020_credential_scopes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("managed_identities", sa.Column("role_revision", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "identity_role_changes",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("record", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("identity_role_changes")
    with op.batch_alter_table("managed_identities") as table:
        table.drop_column("role_revision")
