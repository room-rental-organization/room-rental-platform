"""Add private registration metadata and the prospective publication cohort."""

from alembic import op
import sqlalchemy as sa

revision = "20261209_01"
down_revision = "20261208_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("location", sa.JSON(), nullable=True))
    op.add_column("properties", sa.Column("facility_ids", sa.JSON(), nullable=True))
    op.add_column("rentable_spaces", sa.Column("advertisement_defaults", sa.JSON(), nullable=True))
    op.add_column("rentable_spaces", sa.Column(
        "publication_policy", sa.String(24), nullable=False, server_default="legacy",
    ))
    op.create_check_constraint(
        "rentable_spaces_publication_policy_check", "rentable_spaces",
        "publication_policy IN ('legacy', 'confirmed_opening')",
    )


def downgrade() -> None:
    op.drop_constraint("rentable_spaces_publication_policy_check", "rentable_spaces", type_="check")
    op.drop_column("rentable_spaces", "publication_policy")
    op.drop_column("rentable_spaces", "advertisement_defaults")
    op.drop_column("properties", "facility_ids")
    op.drop_column("properties", "location")
