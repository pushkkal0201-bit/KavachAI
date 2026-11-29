"""Add the persistent moderation queue."""

from alembic import op
import sqlalchemy as sa

revision = "0002_moderation_jobs"
down_revision = "0001_service_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "moderation_jobs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("payload", sa.Text),
        sa.Column("result", sa.JSON),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("available_at", sa.Float, nullable=False),
        sa.Column("expires_at", sa.Float, nullable=False),
        sa.Column("lease_token", sa.String(32)),
        sa.Column("lease_until", sa.Float),
    )
    op.create_index("ix_jobs_available", "moderation_jobs", ["status", "available_at"])
    op.create_index("ix_jobs_expiry", "moderation_jobs", ["expires_at"])
    op.execute("INSERT INTO service_metadata (key, value) VALUES ('job_queue_lock', '1')")


def downgrade() -> None:
    op.execute("DELETE FROM service_metadata WHERE key = 'job_queue_lock'")
    op.drop_table("moderation_jobs")
