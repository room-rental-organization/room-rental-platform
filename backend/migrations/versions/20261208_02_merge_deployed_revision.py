"""Merge the deployed revision marker with the current migration lineage."""

revision = "20261208_02"
down_revision = ("20261208_01", "20261112_21")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
