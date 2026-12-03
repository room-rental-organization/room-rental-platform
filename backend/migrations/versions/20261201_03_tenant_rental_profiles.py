"""Add reusable tenant rental profiles and Ready-to-Move participation."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_03"
down_revision = "20261201_02"
branch_labels = None
depends_on = None


_ID_TYPE = sa.Integer().with_variant(sa.BigInteger(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tenant_rental_profiles",
        sa.Column(
            "profile_id",
            _ID_TYPE,
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("tenant_id", _ID_TYPE, nullable=False),
        sa.Column("minimum_budget", sa.Numeric(10, 2), nullable=True),
        sa.Column("maximum_budget", sa.Numeric(10, 2), nullable=True),
        sa.Column("preferred_room_type", sa.String(length=32), nullable=True),
        sa.Column("expected_move_in_date", sa.Date(), nullable=True),
        sa.Column("expected_duration_months", sa.Integer(), nullable=True),
        sa.Column(
            "participation_status",
            sa.String(length=16),
            server_default="inactive",
            nullable=False,
        ),
        sa.Column("consent_version", sa.String(length=32), nullable=True),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "participation_status IN ('active', 'paused', 'inactive')",
            name="tenant_rental_profiles_participation_status_check",
        ),
        sa.CheckConstraint(
            "minimum_budget IS NULL OR minimum_budget >= 0",
            name="tenant_rental_profiles_minimum_budget_check",
        ),
        sa.CheckConstraint(
            "maximum_budget IS NULL OR maximum_budget >= 0",
            name="tenant_rental_profiles_maximum_budget_check",
        ),
        sa.CheckConstraint(
            "minimum_budget IS NULL OR maximum_budget IS NULL "
            "OR minimum_budget <= maximum_budget",
            name="tenant_rental_profiles_budget_range_check",
        ),
        sa.CheckConstraint(
            "preferred_room_type IS NULL OR preferred_room_type IN "
            "('single_room', 'shared_room', 'bachelor_flat', 'self_contained')",
            name="tenant_rental_profiles_room_type_check",
        ),
        sa.CheckConstraint(
            "expected_duration_months IS NULL OR "
            "expected_duration_months BETWEEN 1 AND 60",
            name="tenant_rental_profiles_duration_check",
        ),
        sa.CheckConstraint(
            "(consent_version IS NULL AND consented_at IS NULL) OR "
            "(consent_version IS NOT NULL AND consented_at IS NOT NULL)",
            name="tenant_rental_profiles_consent_pair_check",
        ),
        sa.CheckConstraint(
            "participation_status = 'inactive' OR "
            "(consent_version IS NOT NULL AND consented_at IS NOT NULL)",
            name="tenant_rental_profiles_participation_consent_check",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["users.user_id"],
            name="tenant_rental_profiles_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("profile_id", name="tenant_rental_profiles_pkey"),
        sa.UniqueConstraint(
            "tenant_id",
            name="tenant_rental_profiles_tenant_id_key",
        ),
    )
    op.create_index(
        "tenant_rental_profiles_status_consent_idx",
        "tenant_rental_profiles",
        ["participation_status", "consent_version"],
    )

    op.create_table(
        "tenant_rental_profile_locations",
        sa.Column("profile_id", _ID_TYPE, nullable=False),
        sa.Column("area_id", _ID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["tenant_rental_profiles.profile_id"],
            name="tenant_rental_profile_locations_profile_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["areas.area_id"],
            name="tenant_rental_profile_locations_area_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "profile_id",
            "area_id",
            name="tenant_rental_profile_locations_pkey",
        ),
    )
    op.create_index(
        "tenant_rental_profile_locations_area_idx",
        "tenant_rental_profile_locations",
        ["area_id"],
    )

    op.create_table(
        "tenant_rental_profile_amenities",
        sa.Column("profile_id", _ID_TYPE, nullable=False),
        sa.Column("amenity_id", _ID_TYPE, nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["tenant_rental_profiles.profile_id"],
            name="tenant_rental_profile_amenities_profile_id_fkey",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["amenity_id"],
            ["amenities.amenity_id"],
            name="tenant_rental_profile_amenities_amenity_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "profile_id",
            "amenity_id",
            name="tenant_rental_profile_amenities_pkey",
        ),
    )
    op.create_index(
        "tenant_rental_profile_amenities_amenity_idx",
        "tenant_rental_profile_amenities",
        ["amenity_id"],
    )

    op.execute(
        sa.text(
            "INSERT INTO tenant_rental_profiles (tenant_id) "
            "SELECT user_roles.user_id FROM user_roles "
            "JOIN roles ON roles.role_id = user_roles.role_id "
            "WHERE roles.name = 'tenant'",
        ),
    )


def downgrade() -> None:
    connection = op.get_bind()
    profile_with_data = connection.execute(
        sa.text(
            "SELECT profile_id FROM tenant_rental_profiles "
            "WHERE minimum_budget IS NOT NULL "
            "OR maximum_budget IS NOT NULL "
            "OR preferred_room_type IS NOT NULL "
            "OR expected_move_in_date IS NOT NULL "
            "OR expected_duration_months IS NOT NULL "
            "OR participation_status <> 'inactive' "
            "OR consent_version IS NOT NULL "
            "OR consented_at IS NOT NULL "
            "OR EXISTS ("
            "SELECT 1 FROM tenant_rental_profile_locations "
            "WHERE tenant_rental_profile_locations.profile_id = "
            "tenant_rental_profiles.profile_id"
            ") "
            "OR EXISTS ("
            "SELECT 1 FROM tenant_rental_profile_amenities "
            "WHERE tenant_rental_profile_amenities.profile_id = "
            "tenant_rental_profiles.profile_id"
            ") LIMIT 1",
        ),
    ).first()
    if profile_with_data is not None:
        raise RuntimeError(
            "Cannot downgrade while tenant rental profile data or consent "
            "exists.",
        )

    op.drop_index(
        "tenant_rental_profile_amenities_amenity_idx",
        table_name="tenant_rental_profile_amenities",
    )
    op.drop_table("tenant_rental_profile_amenities")
    op.drop_index(
        "tenant_rental_profile_locations_area_idx",
        table_name="tenant_rental_profile_locations",
    )
    op.drop_table("tenant_rental_profile_locations")
    op.drop_index(
        "tenant_rental_profiles_status_consent_idx",
        table_name="tenant_rental_profiles",
    )
    op.drop_table("tenant_rental_profiles")
