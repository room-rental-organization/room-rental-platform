"""Add abuse indicators and structured support cases."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_06"
down_revision = "20261202_05"
branch_labels = None
depends_on = None


_NEW_PERMISSIONS = (
    "abuse.read",
    "abuse.manage",
    "support.read",
    "support.manage",
)


def upgrade() -> None:
    op.create_table(
        "abuse_indicators",
        sa.Column(
            "indicator_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("signal_type", sa.String(length=48), nullable=False),
        sa.Column("subject_type", sa.String(length=24), nullable=False),
        sa.Column("subject_id", sa.String(length=128), nullable=False),
        sa.Column("related_resource_type", sa.String(length=32), nullable=True),
        sa.Column("related_resource_id", sa.String(length=128), nullable=True),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("window_minutes", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "priority",
            sa.String(length=16),
            server_default="normal",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default="open",
            nullable=False,
        ),
        sa.Column("assigned_admin_user_id", sa.BigInteger(), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "first_detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "signal_type IN ('repeated_reports', 'listing_activity', "
            "'failed_authentication', 'frequent_enquiries', "
            "'duplicate_enquiries', 'contact_sharing_attempts', "
            "'unusual_admin_activity')",
            name="abuse_indicators_signal_type_check",
        ),
        sa.CheckConstraint(
            "priority IN ('normal', 'high', 'urgent')",
            name="abuse_indicators_priority_check",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'investigating', 'false_positive', "
            "'confirmed', 'resolved')",
            name="abuse_indicators_status_check",
        ),
        sa.CheckConstraint(
            "observation_count >= threshold AND threshold > 1 "
            "AND window_minutes > 0",
            name="abuse_indicators_threshold_check",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_admin_user_id"],
            ["users.user_id"],
            name="abuse_indicators_assigned_admin_user_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_user_id"],
            ["users.user_id"],
            name="abuse_indicators_resolved_by_user_id_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "indicator_id",
            name="abuse_indicators_pkey",
        ),
        sa.UniqueConstraint(
            "signal_type",
            "subject_type",
            "subject_id",
            "window_start",
            name="abuse_indicators_window_subject_key",
        ),
    )
    op.create_index(
        "abuse_indicators_status_created_idx",
        "abuse_indicators",
        ["status", "priority", "created_at"],
    )
    op.create_index(
        "abuse_indicators_subject_idx",
        "abuse_indicators",
        ["subject_type", "subject_id", "last_detected_at"],
    )
    op.create_table(
        "abuse_indicator_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("indicator_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=24), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('assigned', 'status_changed', 'note_added')",
            name="abuse_indicator_history_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["indicator_id"],
            ["abuse_indicators.indicator_id"],
            name="abuse_indicator_history_indicator_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="abuse_indicator_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="abuse_indicator_history_pkey",
        ),
    )
    op.create_index(
        "abuse_indicator_history_created_idx",
        "abuse_indicator_history",
        ["indicator_id", "created_at", "history_id"],
    )
    op.create_table(
        "support_cases",
        sa.Column(
            "case_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("requester_user_id", sa.BigInteger(), nullable=False),
        sa.Column("assigned_admin_user_id", sa.BigInteger(), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("subject", sa.String(length=160), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default="open",
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.String(length=16),
            server_default="normal",
            nullable=False,
        ),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "category IN ('account_assistance', 'listing_assistance', "
            "'verification_problem', 'payment_subscription_dispute', "
            "'technical_support', 'other')",
            name="support_cases_category_check",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_on_user', "
            "'resolved', 'closed')",
            name="support_cases_status_check",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="support_cases_priority_check",
        ),
        sa.ForeignKeyConstraint(
            ["requester_user_id"],
            ["users.user_id"],
            name="support_cases_requester_user_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assigned_admin_user_id"],
            ["users.user_id"],
            name="support_cases_assigned_admin_user_id_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "case_id",
            name="support_cases_pkey",
        ),
    )
    op.create_index(
        "support_cases_requester_created_idx",
        "support_cases",
        ["requester_user_id", "created_at", "case_id"],
    )
    op.create_index(
        "support_cases_queue_idx",
        "support_cases",
        ["status", "priority", "created_at"],
    )
    op.create_table(
        "support_case_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("case_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=24), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('created', 'assigned', 'status_changed', "
            "'priority_changed', 'note_added')",
            name="support_case_history_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["support_cases.case_id"],
            name="support_case_history_case_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="support_case_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="support_case_history_pkey",
        ),
    )
    op.create_index(
        "support_case_history_created_idx",
        "support_case_history",
        ["case_id", "created_at", "history_id"],
    )

    values = ", ".join(f"('{permission}')" for permission in _NEW_PERMISSIONS)
    op.execute(
        sa.text(
            f"""
            WITH inserted AS (
                INSERT INTO admin_permission_grants
                    (user_id, permission, granted_by_user_id)
                SELECT user_roles.user_id, permissions.permission, NULL
                FROM user_roles
                JOIN roles ON roles.role_id = user_roles.role_id
                CROSS JOIN (VALUES {values}) AS permissions(permission)
                WHERE roles.name = 'admin'
                ON CONFLICT (user_id, permission) DO NOTHING
                RETURNING user_id, permission
            )
            INSERT INTO admin_permission_history
                (target_user_id, actor_user_id, actor_type,
                 permission, action, reason)
            SELECT inserted.user_id, NULL, 'system', inserted.permission,
                   'granted', 'Migrated abuse-monitoring and support access.'
            FROM inserted
            """,
        ),
    )


def downgrade() -> None:
    stored_records = op.get_bind().execute(
        sa.text(
            """
            SELECT
                (SELECT count(*) FROM abuse_indicators)
              + (SELECT count(*) FROM support_cases)
            """,
        ),
    ).scalar_one()
    user_permission_changes = op.get_bind().execute(
        sa.text(
            """
            SELECT count(*)
            FROM admin_permission_history
            WHERE actor_type = 'user'
              AND permission IN ('abuse.read', 'abuse.manage',
                                 'support.read', 'support.manage')
            """,
        ),
    ).scalar_one()
    if stored_records or user_permission_changes:
        raise RuntimeError(
            "Cannot downgrade abuse monitoring or support after records or "
            "permission changes have been created.",
        )

    op.execute(
        sa.text(
            """
            DELETE FROM admin_permission_history
            WHERE actor_type = 'system'
              AND permission IN ('abuse.read', 'abuse.manage',
                                 'support.read', 'support.manage')
            """,
        ),
    )
    op.execute(
        sa.text(
            """
            DELETE FROM admin_permission_grants
            WHERE permission IN ('abuse.read', 'abuse.manage',
                                 'support.read', 'support.manage')
            """,
        ),
    )
    op.drop_index(
        "support_case_history_created_idx",
        table_name="support_case_history",
    )
    op.drop_table("support_case_history")
    op.drop_index("support_cases_queue_idx", table_name="support_cases")
    op.drop_index(
        "support_cases_requester_created_idx",
        table_name="support_cases",
    )
    op.drop_table("support_cases")
    op.drop_index(
        "abuse_indicator_history_created_idx",
        table_name="abuse_indicator_history",
    )
    op.drop_table("abuse_indicator_history")
    op.drop_index(
        "abuse_indicators_subject_idx",
        table_name="abuse_indicators",
    )
    op.drop_index(
        "abuse_indicators_status_created_idx",
        table_name="abuse_indicators",
    )
    op.drop_table("abuse_indicators")
