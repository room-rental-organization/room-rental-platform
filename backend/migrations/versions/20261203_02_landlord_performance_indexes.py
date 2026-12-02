"""Add indexes for landlord performance aggregates."""

from alembic import op


revision = "20261203_02"
down_revision = "20261203_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "listings_landlord_id_idx",
        "listings",
        ["landlord_id", "listing_id"],
    )
    op.create_index(
        "contact_requests_listing_requested_idx",
        "contact_requests",
        ["listing_id", "requested_at", "request_id"],
    )
    op.create_index(
        "leads_listing_stage_idx",
        "leads",
        ["listing_id", "stage", "dispute_status", "lead_id"],
    )


def downgrade() -> None:
    op.drop_index("leads_listing_stage_idx", table_name="leads")
    op.drop_index(
        "contact_requests_listing_requested_idx",
        table_name="contact_requests",
    )
    op.drop_index("listings_landlord_id_idx", table_name="listings")
