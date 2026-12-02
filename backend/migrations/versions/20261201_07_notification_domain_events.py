"""Extend the outbox for tenant, saved-search, and enquiry domain events."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_07"
down_revision = "20261201_06"
branch_labels = None
depends_on = None


EVENT_TYPE_CHECK = (
    "event_type IN ('listing_approved', 'vacancy_available', "
    "'vacancy_updated', 'vacancy_closed', 'tenant_ready_to_move', "
    "'saved_search_match', 'vacancy_filled', 'enquiry_updated', "
    "'viewing_updated')"
)

AGGREGATE_CHECK = (
    "((event_type = 'listing_approved' AND listing_id IS NOT NULL "
    "AND vacancy_id IS NULL AND tenant_profile_id IS NULL "
    "AND saved_search_id IS NULL AND contact_request_history_id IS NULL "
    "AND lead_history_id IS NULL) "
    "OR (event_type IN ('vacancy_available', 'vacancy_updated', "
    "'vacancy_closed', 'vacancy_filled') AND vacancy_id IS NOT NULL "
    "AND listing_id IS NULL AND tenant_profile_id IS NULL "
    "AND saved_search_id IS NULL AND contact_request_history_id IS NULL "
    "AND lead_history_id IS NULL) "
    "OR (event_type = 'tenant_ready_to_move' "
    "AND tenant_profile_id IS NOT NULL AND listing_id IS NULL "
    "AND vacancy_id IS NULL AND saved_search_id IS NULL "
    "AND contact_request_history_id IS NULL AND lead_history_id IS NULL) "
    "OR (event_type = 'saved_search_match' AND vacancy_id IS NOT NULL "
    "AND saved_search_id IS NOT NULL AND listing_id IS NULL "
    "AND tenant_profile_id IS NULL AND contact_request_history_id IS NULL "
    "AND lead_history_id IS NULL) "
    "OR (event_type = 'enquiry_updated' "
    "AND contact_request_history_id IS NOT NULL AND listing_id IS NULL "
    "AND vacancy_id IS NULL AND tenant_profile_id IS NULL "
    "AND saved_search_id IS NULL AND lead_history_id IS NULL) "
    "OR (event_type = 'viewing_updated' AND lead_history_id IS NOT NULL "
    "AND listing_id IS NULL AND vacancy_id IS NULL "
    "AND tenant_profile_id IS NULL AND saved_search_id IS NULL "
    "AND contact_request_history_id IS NULL)) "
    "AND (vacancy_event_id IS NULL OR vacancy_id IS NOT NULL)"
)


def upgrade() -> None:
    with op.batch_alter_table(
        "notification_outbox_events",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "notification_outbox_events_event_type_check",
            type_="check",
        )
        batch.drop_constraint(
            "notification_outbox_events_aggregate_check",
            type_="check",
        )
        batch.add_column(sa.Column("vacancy_event_id", sa.BigInteger()))
        batch.add_column(sa.Column("tenant_profile_id", sa.BigInteger()))
        batch.add_column(sa.Column("saved_search_id", sa.BigInteger()))
        batch.add_column(
            sa.Column("contact_request_history_id", sa.BigInteger()),
        )
        batch.add_column(sa.Column("lead_history_id", sa.BigInteger()))
        batch.create_foreign_key(
            "notification_outbox_events_vacancy_event_id_fkey",
            "vacancy_events",
            ["vacancy_event_id"],
            ["event_id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "notification_outbox_events_tenant_profile_id_fkey",
            "tenant_rental_profiles",
            ["tenant_profile_id"],
            ["profile_id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "notification_outbox_events_saved_search_id_fkey",
            "saved_searches",
            ["saved_search_id"],
            ["saved_search_id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "notification_outbox_events_contact_request_history_id_fkey",
            "contact_request_history",
            ["contact_request_history_id"],
            ["history_id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "notification_outbox_events_lead_history_id_fkey",
            "lead_stage_history",
            ["lead_history_id"],
            ["history_id"],
            ondelete="CASCADE",
        )
        batch.create_check_constraint(
            "notification_outbox_events_event_type_check",
            EVENT_TYPE_CHECK,
        )
        batch.create_check_constraint(
            "notification_outbox_events_aggregate_check",
            AGGREGATE_CHECK,
        )

    op.create_index(
        "notification_outbox_events_profile_idx",
        "notification_outbox_events",
        ["tenant_profile_id", "status"],
    )
    op.create_index(
        "notification_outbox_events_saved_search_idx",
        "notification_outbox_events",
        ["saved_search_id", "status"],
    )
    op.create_index(
        "notification_outbox_events_contact_history_idx",
        "notification_outbox_events",
        ["contact_request_history_id", "status"],
    )
    op.create_index(
        "notification_outbox_events_lead_history_idx",
        "notification_outbox_events",
        ["lead_history_id", "status"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    incompatible_rows = bind.execute(
        sa.text(
            "SELECT count(*) FROM notification_outbox_events "
            "WHERE event_type IN ('tenant_ready_to_move', 'saved_search_match', "
            "'vacancy_filled', 'enquiry_updated', 'viewing_updated') "
            "OR vacancy_event_id IS NOT NULL OR tenant_profile_id IS NOT NULL "
            "OR saved_search_id IS NOT NULL "
            "OR contact_request_history_id IS NOT NULL "
            "OR lead_history_id IS NOT NULL",
        ),
    ).scalar_one()
    if incompatible_rows:
        raise RuntimeError(
            "Cannot downgrade while notification domain events reference the "
            "new event types or source records.",
        )

    op.drop_index(
        "notification_outbox_events_lead_history_idx",
        table_name="notification_outbox_events",
    )
    op.drop_index(
        "notification_outbox_events_contact_history_idx",
        table_name="notification_outbox_events",
    )
    op.drop_index(
        "notification_outbox_events_saved_search_idx",
        table_name="notification_outbox_events",
    )
    op.drop_index(
        "notification_outbox_events_profile_idx",
        table_name="notification_outbox_events",
    )
    with op.batch_alter_table(
        "notification_outbox_events",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "notification_outbox_events_event_type_check",
            type_="check",
        )
        batch.drop_constraint(
            "notification_outbox_events_aggregate_check",
            type_="check",
        )
        batch.drop_constraint(
            "notification_outbox_events_vacancy_event_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "notification_outbox_events_tenant_profile_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "notification_outbox_events_saved_search_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "notification_outbox_events_contact_request_history_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "notification_outbox_events_lead_history_id_fkey",
            type_="foreignkey",
        )
        batch.drop_column("lead_history_id")
        batch.drop_column("contact_request_history_id")
        batch.drop_column("saved_search_id")
        batch.drop_column("tenant_profile_id")
        batch.drop_column("vacancy_event_id")
        batch.create_check_constraint(
            "notification_outbox_events_event_type_check",
            "event_type IN ('listing_approved', 'vacancy_available', "
            "'vacancy_updated', 'vacancy_closed')",
        )
        batch.create_check_constraint(
            "notification_outbox_events_aggregate_check",
            "(event_type = 'listing_approved' AND listing_id IS NOT NULL "
            "AND vacancy_id IS NULL) OR "
            "(event_type != 'listing_approved' AND vacancy_id IS NOT NULL "
            "AND listing_id IS NULL)",
        )
