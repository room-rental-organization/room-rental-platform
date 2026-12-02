"""Add indexes for vacancy matching queries."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_04"
down_revision = "20261201_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "listing_moderation_latest_idx",
        "listing_moderation",
        ["listing_id", "decided_at", "moderation_id"],
    )
    op.create_index(
        "vacancies_open_availability_listing_idx",
        "vacancies",
        ["availability_date", "listing_id"],
        postgresql_where=sa.text("status = 'open'"),
        sqlite_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_index(
        "vacancies_open_availability_listing_idx",
        table_name="vacancies",
    )
    op.drop_index(
        "listing_moderation_latest_idx",
        table_name="listing_moderation",
    )
