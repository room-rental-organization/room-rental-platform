"""Add indexes for tenant journey analytics."""

from alembic import op


revision = "20261203_03"
down_revision = "20261203_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "contact_requests_tenant_requested_idx",
        "contact_requests",
        ["tenant_id", "requested_at", "request_id"],
    )
    op.create_index(
        "tenant_rental_profiles_created_at_idx",
        "tenant_rental_profiles",
        ["created_at", "profile_id"],
    )
    op.create_index(
        "saved_listings_tenant_created_idx",
        "saved_listings",
        ["tenant_id", "created_at", "saved_listing_id"],
    )
    op.create_index(
        "occupancies_tenant_created_idx",
        "occupancies",
        ["tenant_id", "created_at", "occupancy_id"],
    )


def downgrade() -> None:
    op.drop_index("occupancies_tenant_created_idx", table_name="occupancies")
    op.drop_index(
        "saved_listings_tenant_created_idx",
        table_name="saved_listings",
    )
    op.drop_index(
        "tenant_rental_profiles_created_at_idx",
        table_name="tenant_rental_profiles",
    )
    op.drop_index(
        "contact_requests_tenant_requested_idx",
        table_name="contact_requests",
    )
