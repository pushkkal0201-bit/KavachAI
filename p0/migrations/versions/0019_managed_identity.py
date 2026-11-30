"""Add managed identities, credentials and attributed history."""

import sqlalchemy as sa
from alembic import op

revision = "0019_managed_identity"
down_revision = "0018_review_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "managed_identities",
        sa.Column("principal", sa.String(64), primary_key=True),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("active", sa.Integer(), nullable=False),
    )
    op.create_table(
        "managed_credentials",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("principal", sa.String(64), sa.ForeignKey("managed_identities.principal"), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=False),
        sa.Column("revoked_at", sa.Float()),
    )
    op.create_table(
        "identity_events",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("occurred_at", sa.Float(), nullable=False),
        sa.Column("event", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    for name in ("identity_events", "managed_credentials", "managed_identities"):
        op.drop_table(name)
