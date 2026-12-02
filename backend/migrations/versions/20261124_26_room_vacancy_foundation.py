"""Add room vacancy and occupancy database foundation."""

from alembic import op
import sqlalchemy as sa


revision = "20261124_26"
down_revision = "20261124_25"
branch_labels = None
depends_on = None


_ID_TYPE = sa.Integer().with_variant(sa.BigInteger(), "postgresql")
_ACTIVE_VACANCY_PREDICATE = sa.text(
    "status IN ('upcoming', 'open', 'paused')",
)


def upgrade() -> None:
    op.create_table(
        "vacancies",
        sa.Column(
            "vacancy_id",
            _ID_TYPE,
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("listing_id", _ID_TYPE, nullable=False),
        sa.Column("availability_date", sa.Date(), nullable=False),
        sa.Column("monthly_rent", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="upcoming",
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('upcoming', 'open', 'paused', 'filled', "
            "'cancelled', 'expired')",
            name="vacancies_status_check",
        ),
        sa.CheckConstraint(
            "monthly_rent > 0",
            name="vacancies_monthly_rent_check",
        ),
        sa.CheckConstraint(
            "expires_at IS NULL OR expires_at >= availability_date",
            name="vacancies_expiry_date_check",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at",
            name="vacancies_completed_at_check",
        ),
        sa.CheckConstraint(
            "(status IN ('filled', 'cancelled', 'expired') "
            "AND completed_at IS NOT NULL) OR "
            "(status IN ('upcoming', 'open', 'paused') "
            "AND completed_at IS NULL)",
            name="vacancies_terminal_status_check",
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["listings.listing_id"],
            name="vacancies_listing_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("vacancy_id", name="vacancies_pkey"),
    )
    op.create_index(
        "vacancies_listing_status_idx",
        "vacancies",
        ["listing_id", "status", "availability_date", "vacancy_id"],
    )
    op.create_index(
        "vacancies_availability_status_idx",
        "vacancies",
        ["availability_date", "status"],
    )
    op.create_index(
        "vacancies_one_active_per_listing_idx",
        "vacancies",
        ["listing_id"],
        unique=True,
        postgresql_where=_ACTIVE_VACANCY_PREDICATE,
        sqlite_where=_ACTIVE_VACANCY_PREDICATE,
    )

    op.create_table(
        "occupancies",
        sa.Column(
            "occupancy_id",
            _ID_TYPE,
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("vacancy_id", _ID_TYPE, nullable=False),
        sa.Column("listing_id", _ID_TYPE, nullable=False),
        sa.Column("tenant_id", _ID_TYPE, nullable=False),
        sa.Column("move_in_date", sa.Date(), nullable=False),
        sa.Column("move_out_date", sa.Date(), nullable=True),
        sa.Column("monthly_rent", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "move_out_date IS NULL OR move_out_date >= move_in_date",
            name="occupancies_move_out_date_check",
        ),
        sa.CheckConstraint(
            "monthly_rent > 0",
            name="occupancies_monthly_rent_check",
        ),
        sa.ForeignKeyConstraint(
            ["vacancy_id"],
            ["vacancies.vacancy_id"],
            name="occupancies_vacancy_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["listing_id"],
            ["listings.listing_id"],
            name="occupancies_listing_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["users.user_id"],
            name="occupancies_tenant_id_fkey",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "occupancy_id",
            name="occupancies_pkey",
        ),
        sa.UniqueConstraint(
            "vacancy_id",
            name="occupancies_vacancy_id_key",
        ),
    )
    op.create_index(
        "occupancies_listing_move_in_idx",
        "occupancies",
        ["listing_id", "move_in_date", "occupancy_id"],
    )
    op.create_index(
        "occupancies_tenant_move_in_idx",
        "occupancies",
        ["tenant_id", "move_in_date", "occupancy_id"],
    )


def downgrade() -> None:
    occupancy_count = op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM occupancies"),
    ).scalar_one()
    vacancy_count = op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM vacancies"),
    ).scalar_one()
    if occupancy_count or vacancy_count:
        raise RuntimeError(
            "Cannot downgrade room-vacancy foundation while vacancy or "
            "occupancy records exist.",
        )

    op.drop_index(
        "occupancies_tenant_move_in_idx",
        table_name="occupancies",
    )
    op.drop_index(
        "occupancies_listing_move_in_idx",
        table_name="occupancies",
    )
    op.drop_table("occupancies")
    op.drop_index(
        "vacancies_one_active_per_listing_idx",
        table_name="vacancies",
    )
    op.drop_index(
        "vacancies_availability_status_idx",
        table_name="vacancies",
    )
    op.drop_index(
        "vacancies_listing_status_idx",
        table_name="vacancies",
    )
    op.drop_table("vacancies")
