"""Support user-managed notification preferences and consent history."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_10"
down_revision = "20261201_09"
branch_labels = None
depends_on = None


PREFERENCE_CATEGORIES = (
    "'vacancy_match', 'saved_search', 'enquiry_updates', "
    "'viewing_updates', 'rental_interest_updates'"
)


def upgrade() -> None:
    with op.batch_alter_table(
        "notification_preferences",
        recreate="auto",
    ) as batch:
        batch.create_check_constraint(
            "notification_preferences_category_check",
            "event_category IN (" + PREFERENCE_CATEGORIES + ")",
        )

    op.create_table(
        "notification_preference_changes",
        sa.Column(
            "change_id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("saved_search_id", sa.BigInteger(), nullable=True),
        sa.Column("event_category", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("consent_action", sa.String(length=16), nullable=False),
        sa.Column("consented_at", sa.DateTime(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_category IN (" + PREFERENCE_CATEGORIES + ")",
            name="notification_preference_changes_category_check",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_preference_changes_channel_check",
        ),
        sa.CheckConstraint(
            "consent_action IN ('granted', 'withdrawn')",
            name="notification_preference_changes_action_check",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.user_id"],
            name="notification_preference_changes_user_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["saved_search_id"],
            ["saved_searches.saved_search_id"],
            name="notification_preference_changes_saved_search_id_fkey",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "change_id",
            name="notification_preference_changes_pkey",
        ),
    )
    op.create_index(
        "notification_preference_changes_user_changed_idx",
        "notification_preference_changes",
        ["user_id", "changed_at"],
    )
    op.create_index(
        "notification_preference_changes_search_changed_idx",
        "notification_preference_changes",
        ["saved_search_id", "changed_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    preference_changes = bind.execute(
        sa.text("SELECT count(*) FROM notification_preference_changes"),
    ).scalar_one()
    newer_preferences = bind.execute(
        sa.text(
            "SELECT count(*) FROM notification_preferences "
            "WHERE event_category != 'vacancy_match'",
        ),
    ).scalar_one()
    if preference_changes or newer_preferences:
        raise RuntimeError(
            "Cannot downgrade while notification preference or consent "
            "history exists.",
        )

    op.drop_index(
        "notification_preference_changes_search_changed_idx",
        table_name="notification_preference_changes",
    )
    op.drop_index(
        "notification_preference_changes_user_changed_idx",
        table_name="notification_preference_changes",
    )
    op.drop_table("notification_preference_changes")
    with op.batch_alter_table(
        "notification_preferences",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "notification_preferences_category_check",
            type_="check",
        )
        batch.create_check_constraint(
            "notification_preferences_category_check",
            "event_category IN ('vacancy_match')",
        )
