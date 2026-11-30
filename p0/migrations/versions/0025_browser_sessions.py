"""Persist tenant-bound browser sessions for managed credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0025_browser_sessions"
down_revision = "0024_scope_formats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "browser_sessions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("tenant", sa.String(64), nullable=False),
        sa.Column("credential_id", sa.String(32), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("csrf_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=False),
    )
    op.create_index("ix_browser_sessions_expiry", "browser_sessions", ["expires_at"])
    op.create_index("ix_browser_sessions_issuer", "browser_sessions", ["credential_id"])


def downgrade() -> None:
    op.drop_table("browser_sessions")
