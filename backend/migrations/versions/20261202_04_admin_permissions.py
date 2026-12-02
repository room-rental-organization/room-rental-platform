"""Add per-administrator permissions for sensitive operations."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_04"
down_revision = "20261202_03"
branch_labels = None
depends_on = None


_PERMISSIONS = (
    "operations.read",
    "accounts.read",
    "accounts.restrict",
    "accounts.roles",
    "listings.review",
    "vacancies.read",
    "vacancies.manage",
    "reports.read",
    "reports.manage",
    "reports.resolve",
    "disputes.read",
    "disputes.resolve",
    "verification.review",
    "verification.evidence.read",
    "notifications.read",
    "permissions.manage",
)


def upgrade() -> None:
    op.create_table(
        "admin_permission_grants",
        sa.Column(
            "grant_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("permission", sa.String(length=64), nullable=False),
        sa.Column("granted_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="admin_permission_grants_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.user_id"],
            name="admin_permission_grants_granted_by_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "grant_id",
            name="admin_permission_grants_pkey",
        ),
        sa.UniqueConstraint(
            "user_id",
            "permission",
            name="admin_permission_grants_user_permission_key",
        ),
    )
    op.create_table(
        "admin_permission_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("target_user_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "actor_type",
            sa.String(length=16),
            server_default="user",
            nullable=False,
        ),
        sa.Column("permission", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('granted', 'revoked')",
            name="admin_permission_history_action_check",
        ),
        sa.CheckConstraint(
            "(actor_type = 'user' AND actor_user_id IS NOT NULL) OR "
            "(actor_type = 'system' AND actor_user_id IS NULL)",
            name="admin_permission_history_actor_check",
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.user_id"],
            name="admin_permission_history_target_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="admin_permission_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="admin_permission_history_pkey",
        ),
    )
    op.create_index(
        "admin_permission_history_target_created_idx",
        "admin_permission_history",
        ["target_user_id", "created_at", "history_id"],
    )
    op.create_table(
        "admin_role_assignment_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("target_user_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_name", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role_name = 'landlord' AND action = 'granted'",
            name="admin_role_assignment_history_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.user_id"],
            name="admin_role_assignment_history_target_user_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="admin_role_assignment_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="admin_role_assignment_history_pkey",
        ),
    )
    op.create_index(
        "admin_role_assignment_history_target_created_idx",
        "admin_role_assignment_history",
        ["target_user_id", "created_at", "history_id"],
    )

    values = ", ".join(f"('{permission}')" for permission in _PERMISSIONS)
    op.execute(
        sa.text(
            f"""
            INSERT INTO admin_permission_grants
                (user_id, permission, granted_by_user_id)
            SELECT user_roles.user_id, permissions.permission, NULL
            FROM user_roles
            JOIN roles ON roles.role_id = user_roles.role_id
            CROSS JOIN (VALUES {values}) AS permissions(permission)
            WHERE roles.name = 'admin'
            ON CONFLICT (user_id, permission) DO NOTHING
            """,
        ),
    )
    op.execute(
        sa.text(
            """
            INSERT INTO admin_permission_history
                (target_user_id, actor_user_id, actor_type,
                 permission, action, reason)
            SELECT grants.user_id, NULL, 'system', grants.permission,
                   'granted',
                   'Migrated existing administrator access.'
            FROM admin_permission_grants AS grants
            JOIN user_roles ON user_roles.user_id = grants.user_id
            JOIN roles ON roles.role_id = user_roles.role_id
            WHERE roles.name = 'admin'
            """,
        ),
    )


def downgrade() -> None:
    has_user_changes = op.get_bind().execute(
        sa.text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM admin_permission_history
                WHERE actor_type = 'user'
            ) OR EXISTS (
                SELECT 1
                FROM admin_role_assignment_history
            )
            """,
        ),
    ).scalar_one()
    if has_user_changes:
        raise RuntimeError(
            "Cannot downgrade administrator permissions after permission "
            "or role changes have been recorded.",
        )
    op.drop_index(
        "admin_role_assignment_history_target_created_idx",
        table_name="admin_role_assignment_history",
    )
    op.drop_table("admin_role_assignment_history")
    op.drop_index(
        "admin_permission_history_target_created_idx",
        table_name="admin_permission_history",
    )
    op.drop_table("admin_permission_history")
    op.drop_table("admin_permission_grants")
