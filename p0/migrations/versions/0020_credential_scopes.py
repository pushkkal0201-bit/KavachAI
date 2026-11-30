"""Add optional managed credential permission scopes."""

import sqlalchemy as sa
from alembic import op
from time import time

revision = "0020_credential_scopes"
down_revision = "0019_managed_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("managed_credentials", sa.Column("scopes", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Downgrading must not turn a restricted key into an unrestricted key.
    credentials = sa.table("managed_credentials", sa.column("revoked_at", sa.Float()))
    op.execute(credentials.update().where(credentials.c.revoked_at.is_(None)).values(revoked_at=time()))
    op.drop_column("managed_credentials", "scopes")
