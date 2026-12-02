"""Bridge the deployed revision marker into the local migration lineage."""

from alembic import op


revision = "20261127_26"
down_revision = "20261124_25"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
