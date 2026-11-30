"""Version scope formats and freeze inherited role permissions."""

import sqlalchemy as sa
from alembic import op

revision = "0024_scope_formats"
down_revision = "0023_job_credential_binding"
branch_labels = None
depends_on = None


# Frozen role permissions for previously unscoped keys.
LEGACY_SCOPES = {
    'developer': ('graph:read', 'integrations:read', 'jobs:cancel', 'jobs:create', 'jobs:read', 'jobs:retry', 'media:process', 'media:read', 'moderation:execute', 'moderation:read', 'passports:create', 'passports:read', 'passports:replay', 'privacy:delete', 'privacy:process', 'privacy:read'),
    'reviewer': ('graph:read', 'media:read', 'moderation:read', 'passports:read', 'passports:replay', 'policies:read', 'reviews:read', 'reviews:write'),
    'policy_manager': ('policies:activate', 'policies:create', 'policies:read', 'policies:simulate'),
    'ml_engineer': ('audit:export', 'audit:read', 'deployments:manage', 'deployments:read', 'drift:manage', 'drift:read', 'evaluations:read', 'evaluations:run', 'models:approve', 'models:read', 'models:register', 'operations:read'),
    'auditor': ('audit:export', 'audit:read', 'deployments:read', 'drift:read', 'evaluations:read', 'graph:read', 'integrations:read', 'models:read', 'moderation:read', 'operations:read', 'passports:read', 'policies:read', 'reviews:read'),
}

def upgrade() -> None:
    op.add_column("managed_credentials", sa.Column("scope_version", sa.Integer(), nullable=False, server_default="1"))
    credentials = sa.table("managed_credentials", sa.column("principal"), sa.column("scopes", sa.JSON()),
                           sa.column("scope_version", sa.Integer()))
    users = sa.table("managed_identities", sa.column("principal"), sa.column("role"))
    for role, scopes in LEGACY_SCOPES.items():
        principals = sa.select(users.c.principal).where(users.c.role == role)
        op.get_bind().execute(credentials.update().where(
            credentials.c.principal.in_(principals),
            sa.or_(credentials.c.scopes.is_(None), sa.cast(credentials.c.scopes, sa.String()) == "null"),
        ).values(scopes=scopes, scope_version=2))


def downgrade() -> None:
    # A rollback cannot silently convert a restricted key into a role-wide key.
    op.execute(sa.text(
        "UPDATE managed_credentials SET revoked_at = expires_at "
        "WHERE scope_version = 2 AND revoked_at IS NULL"
    ))
    with op.batch_alter_table("managed_credentials") as table:
        table.drop_column("scope_version")
