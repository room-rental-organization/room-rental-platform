"""Separate report closure from lead dispute resolution."""

from alembic import op
import sqlalchemy as sa


revision = "20261202_03"
down_revision = "20261202_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TYPE report_reason_enum "
        "ADD VALUE IF NOT EXISTS 'suspicious_payment_request'",
    )
    op.execute(
        "ALTER TYPE report_reason_enum "
        "ADD VALUE IF NOT EXISTS 'policy_violation'",
    )
    op.execute(
        "ALTER TYPE report_action_enum "
        "ADD VALUE IF NOT EXISTS 'priority_changed'",
    )
    op.execute(
        "ALTER TYPE report_action_enum "
        "ADD VALUE IF NOT EXISTS 'escalated'",
    )
    op.execute(
        "ALTER TYPE moderation_decision_enum "
        "ADD VALUE IF NOT EXISTS 'correction_requested'",
    )
    op.execute(
        "ALTER TYPE moderation_decision_enum "
        "ADD VALUE IF NOT EXISTS 'restored'",
    )

    op.add_column(
        "report",
        sa.Column(
            "priority",
            sa.String(length=12),
            server_default="normal",
            nullable=False,
        ),
    )
    op.add_column("report", sa.Column("closure_reason", sa.Text()))
    op.add_column(
        "report",
        sa.Column("assigned_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "report",
        sa.Column("escalated_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "report",
        sa.Column("closed_at", sa.DateTime(timezone=True)),
    )
    op.create_check_constraint(
        "report_priority_check",
        "report",
        "priority IN ('low', 'normal', 'high', 'urgent')",
    )
    op.drop_constraint("report_target_check", "report", type_="check")
    op.create_check_constraint(
        "report_target_check",
        "report",
        "(listing_id IS NOT NULL AND lead_id IS NULL) OR "
        "(listing_id IS NULL AND target_user_id IS NOT NULL "
        "AND lead_id IS NULL) OR "
        "(listing_id IS NULL AND target_user_id IS NULL "
        "AND lead_id IS NOT NULL)",
    )
    op.execute(
        """
        UPDATE report
        SET assigned_at = (
            SELECT MIN(report_history.created_at)
            FROM report_history
            WHERE report_history.report_id = report.report_id
              AND report_history.action = 'assigned'
        ),
        closed_at = (
            SELECT MAX(report_history.created_at)
            FROM report_history
            WHERE report_history.report_id = report.report_id
              AND report_history.action IN ('resolved', 'dismissed')
        ),
        closure_reason = (
            SELECT report_history.note
            FROM report_history
            WHERE report_history.report_id = report.report_id
              AND report_history.action IN ('resolved', 'dismissed')
            ORDER BY report_history.created_at DESC,
                     report_history.history_id DESC
            LIMIT 1
        )
        """,
    )

    op.create_table(
        "lead_dispute_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("lead_id", sa.BigInteger(), nullable=False),
        sa.Column("report_id", sa.BigInteger(), nullable=True),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('opened', 'resolved', 'dismissed')",
            name="lead_dispute_history_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["lead_id"],
            ["leads.lead_id"],
            name="lead_dispute_history_lead_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["report_id"],
            ["report.report_id"],
            name="lead_dispute_history_report_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="lead_dispute_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="lead_dispute_history_pkey",
        ),
    )
    op.create_index(
        "lead_dispute_history_lead_created_idx",
        "lead_dispute_history",
        ["lead_id", "created_at", "history_id"],
    )

    op.add_column(
        "users",
        sa.Column(
            "is_suspended",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.create_table(
        "account_moderation_history",
        sa.Column(
            "history_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("target_user_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_user_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('restricted', 'restored')",
            name="account_moderation_history_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.user_id"],
            name="account_moderation_history_target_user_id_fkey",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.user_id"],
            name="account_moderation_history_actor_user_id_fkey",
        ),
        sa.PrimaryKeyConstraint(
            "history_id",
            name="account_moderation_history_pkey",
        ),
    )


def downgrade() -> None:
    bind = op.get_bind()
    incompatible_data = bind.execute(
        sa.text(
            """
            SELECT
                EXISTS (
                    SELECT 1 FROM report
                    WHERE reason IN (
                        'suspicious_payment_request',
                        'policy_violation'
                    )
                    OR (
                        listing_id IS NOT NULL
                        AND target_user_id IS NOT NULL
                    )
                ) OR EXISTS (
                    SELECT 1 FROM listing_moderation
                    WHERE decision IN ('correction_requested', 'restored')
                ) OR EXISTS (
                    SELECT 1 FROM account_moderation_history
                ) OR EXISTS (
                    SELECT 1 FROM lead_dispute_history
                )
            """,
        ),
    ).scalar_one()
    if incompatible_data:
        raise RuntimeError(
            "Cannot downgrade reporting and moderation while new decisions "
            "or audit history exist.",
        )

    op.drop_table("account_moderation_history")
    op.drop_column("users", "is_suspended")
    op.drop_index(
        "lead_dispute_history_lead_created_idx",
        table_name="lead_dispute_history",
    )
    op.drop_table("lead_dispute_history")
    op.drop_constraint("report_target_check", "report", type_="check")
    op.create_check_constraint(
        "report_target_check",
        "report",
        "(listing_id IS NOT NULL AND target_user_id IS NULL "
        "AND lead_id IS NULL) OR "
        "(listing_id IS NULL AND target_user_id IS NOT NULL "
        "AND lead_id IS NULL) OR "
        "(listing_id IS NULL AND target_user_id IS NULL "
        "AND lead_id IS NOT NULL)",
    )
    op.drop_constraint("report_priority_check", "report", type_="check")
    op.drop_column("report", "closed_at")
    op.drop_column("report", "escalated_at")
    op.drop_column("report", "assigned_at")
    op.drop_column("report", "closure_reason")
    op.drop_column("report", "priority")
