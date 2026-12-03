"""Complete in-app history and WhatsApp delivery receipts."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_09"
down_revision = "20261201_08"
branch_labels = None
depends_on = None


PREVIOUS_EVENT_TYPES = (
    "'interest_registered', 'interest_status_updated', 'interest_promoted', "
    "'interest_expired', 'opportunity_closed', 'interest_withdrawn', "
    "'saved_search_match', 'vacancy_match', 'vacancy_updated'"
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
        batch.add_column(sa.Column("contact_request_id", sa.BigInteger()))
        batch.add_column(sa.Column("lead_id", sa.BigInteger()))
        batch.create_foreign_key(
            "rental_interest_notifications_contact_request_id_fkey",
            "contact_requests",
            ["contact_request_id"],
            ["request_id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "rental_interest_notifications_lead_id_fkey",
            "leads",
            ["lead_id"],
            ["lead_id"],
            ondelete="SET NULL",
        )
        batch.create_check_constraint(
            "rental_interest_notifications_event_type_check",
            "event_type IN ("
            + PREVIOUS_EVENT_TYPES
            + ", 'enquiry_updated', 'viewing_updated')",
        )

    op.create_index(
        "rental_interest_notifications_contact_request_idx",
        "rental_interest_notifications",
        ["contact_request_id"],
    )
    op.create_index(
        "rental_interest_notifications_lead_idx",
        "rental_interest_notifications",
        ["lead_id"],
    )

    with op.batch_alter_table(
        "notification_delivery_attempts",
        recreate="auto",
    ) as batch:
        batch.add_column(sa.Column("provider_status", sa.String(length=16)))
        batch.add_column(sa.Column("provider_status_at", sa.DateTime()))
        batch.create_check_constraint(
            "notification_delivery_attempts_provider_status_check",
            "provider_status IS NULL OR provider_status IN "
            "('pending', 'sent', 'delivered', 'read', 'failed')",
        )

    op.create_index(
        "notification_delivery_attempts_provider_reference_idx",
        "notification_delivery_attempts",
        ["provider_reference"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    incompatible_notifications = bind.execute(
        sa.text(
            "SELECT count(*) FROM rental_interest_notifications "
            "WHERE event_type IN ('enquiry_updated', 'viewing_updated') "
            "OR contact_request_id IS NOT NULL OR lead_id IS NOT NULL",
        ),
    ).scalar_one()
    provider_receipts = bind.execute(
        sa.text(
            "SELECT count(*) FROM notification_delivery_attempts "
            "WHERE provider_status IS NOT NULL "
            "OR provider_status_at IS NOT NULL",
        ),
    ).scalar_one()
    if incompatible_notifications or provider_receipts:
        raise RuntimeError(
            "Cannot downgrade while enquiry/viewing notifications or "
            "WhatsApp provider receipt history exists.",
        )

    op.drop_index(
        "notification_delivery_attempts_provider_reference_idx",
        table_name="notification_delivery_attempts",
    )
    with op.batch_alter_table(
        "notification_delivery_attempts",
        recreate="auto",
    ) as batch:
        batch.drop_constraint(
            "notification_delivery_attempts_provider_status_check",
            type_="check",
        )
        batch.drop_column("provider_status_at")
        batch.drop_column("provider_status")

    op.drop_index(
        "rental_interest_notifications_lead_idx",
        table_name="rental_interest_notifications",
    )
    op.drop_index(
        "rental_interest_notifications_contact_request_idx",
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
            "rental_interest_notifications_contact_request_id_fkey",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "rental_interest_notifications_lead_id_fkey",
            type_="foreignkey",
        )
        batch.drop_column("lead_id")
        batch.drop_column("contact_request_id")
        batch.create_check_constraint(
            "rental_interest_notifications_event_type_check",
            "event_type IN (" + PREVIOUS_EVENT_TYPES + ")",
        )
