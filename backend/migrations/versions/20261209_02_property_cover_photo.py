"""Store one private cover photo per property."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_02"
down_revision = "20261209_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "property_cover_photos",
        sa.Column("property_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("landlord_id", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(16), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["property_id", "landlord_id"], ["properties.property_id", "properties.landlord_id"],
            name="property_cover_photos_owner_fkey", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("content_type IN ('image/jpeg', 'image/png', 'image/webp')", name="property_cover_photos_type_check"),
        sa.CheckConstraint("length(content) BETWEEN 1 AND 2097152", name="property_cover_photos_size_check"),
    )


def downgrade() -> None:
    op.drop_table("property_cover_photos")
