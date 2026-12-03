"""Schedule saved-search digests and notification delivery windows."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_11"
down_revision = "20261201_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_delivery_settings",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="UTC",
            nullable=False,
        ),
        sa.Column(
            "saved_search_frequency",
            sa.String(length=12),
            server_default="immediate",
            nullable=False,
        ),
        sa.Column(
            "quiet_hours_enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("quiet_hours_start", sa.Time(), nullable=True),
        sa.Column("quiet_hours_end", sa.Time(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "saved_search_frequency IN ('immediate', 'daily')",
            name="notification_delivery_settings_frequency_check",
        ),
        sa.CheckConstraint(
            "quiet_hours_enabled = false OR "
            "(quiet_hours_start IS NOT NULL AND "
            "quiet_hours_end IS NOT NULL AND "
            "quiet_hours_start != quiet_hours_end)",
            name="notification_delivery_settings_quiet_hours_check",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="notification_delivery_settings_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id",
            name="notification_delivery_settings_pkey",
        ),
    )
    with op.batch_alter_table(
        "notification_outbox_events",
        recreate="auto",
    ) as batch:
        batch.add_column(
            sa.Column("delivery_frequency", sa.String(length=12)),
        )
    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.add_column(sa.Column("digest_key", sa.String(length=160)))
        batch.add_column(
            sa.Column(
                "digest_count",
                sa.Integer(),
                server_default="1",
                nullable=False,
            ),
        )
    op.create_index(
        "rental_interest_notifications_digest_key_idx",
        "rental_interest_notifications",
        ["digest_key"],
        unique=True,
    )
    op.create_table(
        "notification_digest_items",
        sa.Column(
            "item_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("notification_id", sa.BigInteger(), nullable=False),
        sa.Column("outbox_event_id", sa.BigInteger(), nullable=False),
        sa.Column("saved_search_id", sa.BigInteger(), nullable=True),
        sa.Column("listing_id", sa.BigInteger(), nullable=True),
        sa.Column("vacancy_id", sa.BigInteger(), nullable=True),
        sa.Column("source_key", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "listing_id IS NOT NULL OR vacancy_id IS NOT NULL",
            name="notification_digest_items_resource_check",
        ),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["rental_interest_notifications.notification_id"],
            name="notification_digest_items_notification_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["outbox_event_id"],
            ["notification_outbox_events.outbox_event_id"],
            name="notification_digest_items_outbox_event_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["saved_search_id"],
            ["saved_searches.saved_search_id"],
            name="notification_digest_items_saved_search_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["listings.listing_id"],
            name="notification_digest_items_listing_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancies.vacancy_id"],
            name="notification_digest_items_vacancy_id_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "item_id",
            name="notification_digest_items_pkey",
        ),
        sa.UniqueConstraint(
            "source_key",
            name="notification_digest_items_source_key",
        ),
    )
    op.create_index(
        "notification_digest_items_notification_idx",
        "notification_digest_items",
        ["notification_id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    digest_items = bind.execute(
        sa.text("SELECT count(*) FROM notification_digest_items"),
    ).scalar_one()
    delivery_settings = bind.execute(
        sa.text("SELECT count(*) FROM notification_delivery_settings"),
    ).scalar_one()
    digests = bind.execute(
        sa.text(
            "SELECT count(*) FROM rental_interest_notifications "
            "WHERE digest_key IS NOT NULL",
        ),
    ).scalar_one()
    if digest_items or delivery_settings or digests:
        raise RuntimeError(
            "Cannot downgrade while scheduled-alert settings or digest "
            "history exists.",
        )

    op.drop_index(
        "notification_digest_items_notification_idx",
        table_name="notification_digest_items",
    )
    op.drop_table("notification_digest_items")
    with op.batch_alter_table(
        "notification_outbox_events",
        recreate="auto",
    ) as batch:
        batch.drop_column("delivery_frequency")
    op.drop_index(
        "rental_interest_notifications_digest_key_idx",
        table_name="rental_interest_notifications",
    )
    with op.batch_alter_table(
        "rental_interest_notifications",
        recreate="auto",
    ) as batch:
        batch.drop_column("digest_count")
        batch.drop_column("digest_key")
    op.drop_table("notification_delivery_settings")
