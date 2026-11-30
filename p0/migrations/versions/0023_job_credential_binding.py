"""Bind managed jobs to their issuing credential."""

import sqlalchemy as sa
from alembic import op

revision = "0023_job_credential_binding"
down_revision = "0022_resource_governor"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("moderation_jobs", sa.Column("issuer_credential_id", sa.String(32)))


def downgrade() -> None:
    op.execute(sa.text(
        "UPDATE moderation_jobs SET status = 'cancelled', payload = NULL, lease_token = NULL, lease_until = NULL "
        "WHERE issuer_credential_id IS NOT NULL AND status IN ('queued', 'running', 'failed')"
    ))
    with op.batch_alter_table("moderation_jobs") as table:
        table.drop_column("issuer_credential_id")
