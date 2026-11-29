"""Route durable jobs by modality while preserving existing text jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0006_job_kind"
down_revision = "0005_model_artifacts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "moderation_jobs", sa.Column("kind", sa.String(16), nullable=False, server_default="text"),
    )
    op.create_index("ix_jobs_kind_available", "moderation_jobs", ["kind", "status", "available_at"])


def downgrade() -> None:
    # Legacy text workers cannot interpret media payloads or results.
    pending = op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM moderation_jobs WHERE kind <> 'text'"))
    if pending:
        raise RuntimeError("Wait for media job retention to expire before downgrading")
    op.drop_index("ix_jobs_kind_available", table_name="moderation_jobs")
    with op.batch_alter_table("moderation_jobs") as batch:
        batch.drop_column("kind")
