"""Store model provenance and authenticated lifecycle events."""

import sqlalchemy as sa
from alembic import op

revision = "0005_model_artifacts"
down_revision = "0004_review_policies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_artifacts",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("manifest", sa.JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
    )
    op.create_table(
        "model_artifact_audit",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("event", sa.JSON, nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
    )
    op.create_index("ix_model_artifact_audit_sha256", "model_artifact_audit", ["sha256"])


def downgrade() -> None:
    op.drop_table("model_artifact_audit")
    op.drop_table("model_artifacts")
