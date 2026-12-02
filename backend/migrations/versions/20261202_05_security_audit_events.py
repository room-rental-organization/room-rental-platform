"""Add immutable security audit events and audit-read permission."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_05"
down_revision = "20261202_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "security_audit_events",
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=True),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("action_type", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "outcome",
            sa.String(length=16),
            server_default="success",
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('success', 'denied', 'failed')",
            name="security_audit_events_outcome_check",
        ),
        sa.PrimaryKeyConstraint(
            "event_id",
            name="security_audit_events_pkey",
        ),
    )
    op.create_index(
        "security_audit_events_created_idx",
        "security_audit_events",
        ["created_at", "event_id"],
    )
    op.create_index(
        "security_audit_events_resource_idx",
        "security_audit_events",
        ["resource_type", "resource_id", "created_at"],
    )
    op.create_index(
        "security_audit_events_actor_created_idx",
        "security_audit_events",
        ["actor_user_id", "created_at"],
    )
    op.execute(
        """
        CREATE FUNCTION prevent_security_audit_events_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'security_audit_events is append-only';
        END;
        $$
        """,
    )
    op.execute(
        """
        CREATE TRIGGER security_audit_events_immutable
        BEFORE UPDATE OR DELETE ON security_audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_security_audit_events_mutation()
        """,
    )
    op.execute(
        sa.text(
            """
            INSERT INTO admin_permission_grants
                (user_id, permission, granted_by_user_id)
            SELECT user_roles.user_id, 'audit.read', NULL
            FROM user_roles
            JOIN roles ON roles.role_id = user_roles.role_id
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
            SELECT grants.user_id, NULL, 'system', 'audit.read',
                   'granted', 'Migrated existing administrator audit access.'
            FROM admin_permission_grants AS grants
            JOIN user_roles ON user_roles.user_id = grants.user_id
            JOIN roles ON roles.role_id = user_roles.role_id
            WHERE roles.name = 'admin'
              AND grants.permission = 'audit.read'
            """,
        ),
    )


def downgrade() -> None:
    event_count = op.get_bind().execute(
        sa.text("SELECT count(*) FROM security_audit_events"),
    ).scalar_one()
    if event_count:
        raise RuntimeError(
            "Cannot downgrade security audit events after records exist.",
        )
    op.drop_table("security_audit_events")
    op.execute(
        "DROP FUNCTION prevent_security_audit_events_mutation()",
    )
    op.execute(
        sa.text(
            """
            DELETE FROM admin_permission_history
            WHERE permission = 'audit.read' AND actor_type = 'system'
            """,
        ),
    )
    op.execute(
        sa.text(
            "DELETE FROM admin_permission_grants WHERE permission = 'audit.read'",
        ),
    )
