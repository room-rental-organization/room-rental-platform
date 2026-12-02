"""Add notification scheduling state and per-channel delivery history."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_06"
down_revision = "20261201_05"
branch_labels = None
depends_on = None


def _notification_type_case() -> str:
    return (
        "CASE "
        "WHEN event_type IN ('interest_registered', "
        "'interest_status_updated', 'interest_promoted', 'interest_expired', "
        "'opportunity_closed', 'interest_withdrawn') THEN 'rental_interest' "
        "WHEN event_type = 'saved_search_match' THEN 'saved_search' "
        "WHEN event_type IN ('vacancy_match', 'vacancy_updated') "
        "THEN 'vacancy_match' ELSE 'general' END"
    )


def _notification_status_case() -> str:
    return (
        "CASE "
        "WHEN whatsapp_delivery_status = 'sending' THEN 'processing' "
        "WHEN whatsapp_delivery_status = 'pending' THEN 'pending' "
        "WHEN whatsapp_delivery_status = 'failed' AND in_app_visible = false "
        "THEN 'failed' "
        "WHEN whatsapp_delivery_status = 'skipped' AND in_app_visible = false "
        "THEN 'cancelled' ELSE 'sent' END"
    )


def upgrade() -> None:
    with op.batch_alter_table(
        "notification_preferences",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "notification_preferences_category_check",
            type_="check",
        )

    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.add_column(
            sa.Column(
                "notification_type",
                sa.String(length=32),
                server_default="general",
                nullable=False,
            ),
        )
        batch.add_column(
            sa.Column(
                "status",
                sa.String(length=12),
                server_default="pending",
                nullable=False,
            ),
        )
        batch.add_column(
            sa.Column(
                "scheduled_at",
                sa.DateTime(),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )
        batch.add_column(sa.Column("processing_at", sa.DateTime()))
        batch.add_column(sa.Column("tenant_profile_id", sa.BigInteger()))
        batch.add_column(sa.Column("saved_search_id", sa.BigInteger()))
        batch.create_foreign_key(
            "rental_interest_notifications_tenant_profile_id_fkey",
            "tenant_rental_profiles",
            ["tenant_profile_id"],
            ["profile_id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "rental_interest_notifications_saved_search_id_fkey",
            "saved_searches",
            ["saved_search_id"],
            ["saved_search_id"],
            ondelete="SET NULL",
        )
        batch.create_check_constraint(
            "rental_interest_notifications_status_check",
            "status IN ('pending', 'processing', 'sent', 'failed', "
            "'cancelled')",
        )

    op.execute(
        sa.text(
            "UPDATE rental_interest_notifications "
            "SET notification_type = " + _notification_type_case()
            + ", status = " + _notification_status_case()
            + ", scheduled_at = COALESCE(whatsapp_next_attempt_at, created_at), "
            "processing_at = CASE "
            "WHEN whatsapp_delivery_status = 'sending' "
            "THEN whatsapp_started_at ELSE NULL END",
        ),
    )
    op.create_index(
        "rental_interest_notifications_status_schedule_idx",
        "rental_interest_notifications",
        ["status", "scheduled_at"],
    )
    op.create_index(
        "rental_interest_notifications_type_created_idx",
        "rental_interest_notifications",
        ["notification_type", "created_at"],
    )

    op.create_table(
        "notification_delivery_attempts",
        sa.Column(
            "delivery_attempt_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("notification_id", sa.BigInteger(), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column(
            "outcome",
            sa.String(length=12),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("provider_reference", sa.String(length=255)),
        sa.Column("error_details", sa.String(length=255)),
        sa.Column(
            "attempted_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_delivery_attempts_channel_check",
        ),
        sa.CheckConstraint(
            "outcome IN ('pending', 'success', 'failed')",
            name="notification_delivery_attempts_outcome_check",
        ),
        sa.CheckConstraint(
            "attempt_number >= 1",
            name="notification_delivery_attempts_attempt_number_check",
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["rental_interest_notifications.notification_id"],
            name="notification_delivery_attempts_notification_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "delivery_attempt_id",
            name="notification_delivery_attempts_pkey",
        ),
        sa.UniqueConstraint(
            "notification_id",
            "channel",
            "attempt_number",
            name="notification_delivery_attempts_notification_channel_attempt_key",
        ),
    )
    op.create_index(
        "notification_delivery_attempts_status_time_idx",
        "notification_delivery_attempts",
        ["outcome", "attempted_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    attempt_rows = bind.execute(
        sa.text("SELECT count(*) FROM notification_delivery_attempts"),
    ).scalar_one()
    extra_preferences = bind.execute(
        sa.text(
            "SELECT count(*) FROM notification_preferences "
            "WHERE event_category != 'vacancy_match'",
        ),
    ).scalar_one()
    non_reconstructable_notifications = bind.execute(
        sa.text(
            "SELECT count(*) FROM rental_interest_notifications "
            "WHERE tenant_profile_id IS NOT NULL OR saved_search_id IS NOT NULL "
            "OR notification_type != "
            + _notification_type_case()
            + " OR status != "
            + _notification_status_case()
            + " OR (processing_at IS NOT NULL AND processing_at != "
            "whatsapp_started_at) "
            "OR scheduled_at != COALESCE(whatsapp_next_attempt_at, created_at)",
        ),
    ).scalar_one()
    if attempt_rows or extra_preferences or non_reconstructable_notifications:
        raise RuntimeError(
            "Cannot downgrade notification delivery history while delivery "
            "attempts, new preference categories, or non-reconstructable "
            "notification state exists.",
        )

    op.drop_index(
        "notification_delivery_attempts_status_time_idx",
        table_name="notification_delivery_attempts",
    )
    op.drop_table("notification_delivery_attempts")
    op.drop_index(
        "rental_interest_notifications_type_created_idx",
        table_name="rental_interest_notifications",
    )
    op.drop_index(
        "rental_interest_notifications_status_schedule_idx",
        table_name="rental_interest_notifications",
    )
    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "rental_interest_notifications_status_check",
            type_="check",
        )
        batch.drop_constraint(
            "rental_interest_notifications_tenant_profile_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "rental_interest_notifications_saved_search_id_fkey",
            type_="foreignkey",
        )
        batch.drop_column("saved_search_id")
        batch.drop_column("tenant_profile_id")
        batch.drop_column("processing_at")
        batch.drop_column("scheduled_at")
        batch.drop_column("status")
        batch.drop_column("notification_type")
    with op.batch_alter_table(
        "notification_preferences",
        recreate="auto",
    ) as batch:
        batch.create_check_constraint(
            "notification_preferences_category_check",
            "event_category IN ('vacancy_match')",
        )
