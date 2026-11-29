"""Store immutable model cards and signed review history."""

import sqlalchemy as sa
from alembic import op

revision = "0015_model_lifecycle"
down_revision = "0014_drift_monitoring"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_versions",
        sa.Column("sha256", sa.String(64), sa.ForeignKey("model_artifacts.sha256"), primary_key=True),
        sa.Column("family", sa.String(64), nullable=False),
        sa.Column("revision", sa.String(128), nullable=False),
        sa.Column("card", sa.JSON, nullable=False),
        sa.Column("submitter", sa.String(64), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.Float),
        sa.UniqueConstraint("family", "revision", name="uq_model_family_revision"),
    )
    op.create_table(
        "model_version_events",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("sha256", sa.String(64), sa.ForeignKey("model_versions.sha256"), nullable=False),
        sa.Column("event", sa.JSON, nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
    )
    op.create_index("ix_model_version_events_sha256", "model_version_events", ["sha256"])


def downgrade() -> None:
    op.drop_table("model_version_events")
    op.drop_table("model_versions")
