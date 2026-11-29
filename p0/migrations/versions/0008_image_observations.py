"""Store image analysis summaries and recent perceptual fingerprints."""

import sqlalchemy as sa
from alembic import op

revision = "0008_image_observations"
down_revision = "0007_decision_passports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "image_observations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("perceptual_hash", sa.String(16), nullable=False),
        sa.Column("report", sa.JSON, nullable=False),
    )
    op.create_index("ix_image_observations_created", "image_observations", ["created_at", "id"])
    op.bulk_insert(
        sa.table("service_metadata", sa.column("key"), sa.column("value")),
        [{"key": "image_observations_lock", "value": "1"}],
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM service_metadata WHERE key = 'image_observations_lock'"))
    op.drop_table("image_observations")
