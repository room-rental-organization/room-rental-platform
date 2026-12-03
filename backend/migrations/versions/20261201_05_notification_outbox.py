"""Extend the notification feed with vacancy alerts and a transactional outbox."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_05"
down_revision = "20261201_04"
branch_labels = None
depends_on = None


OLD_EVENT_TYPES = (
    "'interest_registered', 'interest_status_updated', "
    "'interest_promoted', 'interest_expired', 'opportunity_closed', "
    "'interest_withdrawn'"
)


def upgrade() -> None:
    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "rental_interest_notifications_event_type_check",
            type_="check",
        )
        batch.alter_column(
            "interest_id",
            existing_type=sa.BigInteger(),
            nullable=True,
        )
        batch.alter_column(
            "listing_id",
            existing_type=sa.BigInteger(),
            nullable=True,
        )
        batch.add_column(sa.Column("vacancy_id", sa.BigInteger()))
        batch.add_column(
            sa.Column(
                "in_app_visible",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            ),
        )
        batch.add_column(
            sa.Column(
                "whatsapp_attempts",
                sa.Integer(),
                server_default="0",
                nullable=False,
            ),
        )
        batch.add_column(
            sa.Column("whatsapp_next_attempt_at", sa.DateTime()),
        )
        batch.create_foreign_key(
            "rental_interest_notifications_vacancy_id_fkey",
            "vacancies",
            ["vacancy_id"],
            ["vacancy_id"],
            ondelete="SET NULL",
        )
        batch.create_check_constraint(
            "rental_interest_notifications_event_type_check",
            "event_type IN ("
            + OLD_EVENT_TYPES
            + ", 'saved_search_match', 'vacancy_match', 'vacancy_updated')",
        )
        batch.create_check_constraint(
            "rental_interest_notifications_whatsapp_attempts_check",
            "whatsapp_attempts BETWEEN 0 AND 3",
        )
    op.create_index(
        "rental_interest_notifications_vacancy_idx",
        "rental_interest_notifications",
        ["vacancy_id", "whatsapp_delivery_status"],
    )
    op.create_index(
        "rental_interest_notifications_whatsapp_due_idx",
        "rental_interest_notifications",
        [
            "whatsapp_delivery_status",
            "whatsapp_next_attempt_at",
            "created_at",
        ],
    )
    op.create_index(
        "saved_searches_enabled_alerts_optin_idx",
        "saved_searches",
        ["alerts_enabled", "alerts_opted_in_at"],
        postgresql_where=sa.text("alerts_enabled IS TRUE"),
        sqlite_where=sa.text("alerts_enabled = 1"),
    )

    op.create_table(
        "notification_outbox_events",
        sa.Column(
            "outbox_event_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("event_key", sa.String(length=160), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("listing_id", sa.BigInteger(), nullable=True),
        sa.Column("vacancy_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=12),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "available_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "event_type IN ('listing_approved', 'vacancy_available', "
            "'vacancy_updated', 'vacancy_closed')",
            name="notification_outbox_events_event_type_check",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'processed', 'failed')",
            name="notification_outbox_events_status_check",
        ),
        sa.CheckConstraint(
            "(event_type = 'listing_approved' AND listing_id IS NOT NULL "
            "AND vacancy_id IS NULL) OR "
            "(event_type != 'listing_approved' AND vacancy_id IS NOT NULL "
            "AND listing_id IS NULL)",
            name="notification_outbox_events_aggregate_check",
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["listings.listing_id"],
            name="notification_outbox_events_listing_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancies.vacancy_id"],
            name="notification_outbox_events_vacancy_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "outbox_event_id",
            name="notification_outbox_events_pkey",
        ),
        sa.UniqueConstraint(
            "event_key",
            name="notification_outbox_events_event_key_key",
        ),
    )
    op.create_index(
        "notification_outbox_events_pending_idx",
        "notification_outbox_events",
        ["status", "available_at", "outbox_event_id"],
    )
    op.create_index(
        "notification_outbox_events_vacancy_idx",
        "notification_outbox_events",
        ["vacancy_id", "status"],
    )

    op.create_table(
        "notification_preferences",
        sa.Column(
            "preference_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("event_category", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("consented_at", sa.DateTime(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_category IN ('vacancy_match')",
            name="notification_preferences_category_check",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_preferences_channel_check",
        ),
        sa.CheckConstraint(
            "enabled = false OR consented_at IS NOT NULL",
            name="notification_preferences_consent_check",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="notification_preferences_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "preference_id",
            name="notification_preferences_pkey",
        ),
        sa.UniqueConstraint(
            "user_id",
            "event_category",
            "channel",
            name="notification_preferences_user_category_channel_key",
        ),
    )
    op.create_index(
        "notification_preferences_user_idx",
        "notification_preferences",
        ["user_id", "event_category", "channel"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    incompatible_rows = bind.execute(
        sa.text(
            "SELECT count(*) FROM rental_interest_notifications "
            "WHERE interest_id IS NULL OR listing_id IS NULL "
            "OR event_type NOT IN ("
            + OLD_EVENT_TYPES
            + ")",
        ),
    ).scalar_one()
    outbox_rows = bind.execute(
        sa.text("SELECT count(*) FROM notification_outbox_events"),
    ).scalar_one()
    preference_rows = bind.execute(
        sa.text("SELECT count(*) FROM notification_preferences"),
    ).scalar_one()
    if incompatible_rows or outbox_rows or preference_rows:
        raise RuntimeError(
            "Cannot downgrade while new notifications, outbox events, or "
            "channel preferences exist; preserve them before removing the "
            "notification schema.",
        )

    op.drop_index(
        "notification_preferences_user_idx",
        table_name="notification_preferences",
    )
    op.drop_table("notification_preferences")
    op.drop_index(
        "saved_searches_enabled_alerts_optin_idx",
        table_name="saved_searches",
    )
    op.drop_index(
        "notification_outbox_events_vacancy_idx",
        table_name="notification_outbox_events",
    )
    op.drop_index(
        "notification_outbox_events_pending_idx",
        table_name="notification_outbox_events",
    )
    op.drop_table("notification_outbox_events")
    op.drop_index(
        "rental_interest_notifications_vacancy_idx",
        table_name="rental_interest_notifications",
    )
    op.drop_index(
        "rental_interest_notifications_whatsapp_due_idx",
        table_name="rental_interest_notifications",
    )
    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "rental_interest_notifications_event_type_check",
            type_="check",
        )
        batch.drop_constraint(
            "rental_interest_notifications_whatsapp_attempts_check",
            type_="check",
        )
        batch.drop_constraint(
            "rental_interest_notifications_vacancy_id_fkey",
            type_="foreignkey",
        )
        batch.drop_column("whatsapp_next_attempt_at")
        batch.drop_column("whatsapp_attempts")
        batch.drop_column("in_app_visible")
        batch.drop_column("vacancy_id")
        batch.alter_column(
            "interest_id",
            existing_type=sa.BigInteger(),
            nullable=False,
        )
        batch.alter_column(
            "listing_id",
            existing_type=sa.BigInteger(),
            nullable=False,
        )
        batch.create_check_constraint(
            "rental_interest_notifications_event_type_check",
            "event_type IN (" + OLD_EVENT_TYPES + ")",
        )
