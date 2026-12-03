from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.amenity import Amenity
from app.models.area import Area
from app.models.user import User


tenant_rental_profile_locations = Table(
    "tenant_rental_profile_locations",
    Base.metadata,
    Column(
        "profile_id",
        BigInteger,
        ForeignKey(
            "tenant_rental_profiles.profile_id",
            name="tenant_rental_profile_locations_profile_id_fkey",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column(
        "area_id",
        BigInteger,
        ForeignKey(
            "areas.area_id",
            name="tenant_rental_profile_locations_area_id_fkey",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
)

tenant_rental_profile_amenities = Table(
    "tenant_rental_profile_amenities",
    Base.metadata,
    Column(
        "profile_id",
        BigInteger,
        ForeignKey(
            "tenant_rental_profiles.profile_id",
            name="tenant_rental_profile_amenities_profile_id_fkey",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column(
        "amenity_id",
        BigInteger,
        ForeignKey(
            "amenities.amenity_id",
            name="tenant_rental_profile_amenities_amenity_id_fkey",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
)


class TenantRentalProfile(Base):
    __tablename__ = "tenant_rental_profiles"
    __table_args__ = (
        CheckConstraint(
            "participation_status IN ('active', 'paused', 'inactive')",
            name="tenant_rental_profiles_participation_status_check",
        ),
        CheckConstraint(
            "minimum_budget IS NULL OR minimum_budget >= 0",
            name="tenant_rental_profiles_minimum_budget_check",
        ),
        CheckConstraint(
            "maximum_budget IS NULL OR maximum_budget >= 0",
            name="tenant_rental_profiles_maximum_budget_check",
        ),
        CheckConstraint(
            "minimum_budget IS NULL OR maximum_budget IS NULL "
            "OR minimum_budget <= maximum_budget",
            name="tenant_rental_profiles_budget_range_check",
        ),
        CheckConstraint(
            "preferred_room_type IS NULL OR preferred_room_type IN "
            "('single_room', 'shared_room', 'bachelor_flat', 'self_contained')",
            name="tenant_rental_profiles_room_type_check",
        ),
        CheckConstraint(
            "expected_duration_months IS NULL OR "
            "expected_duration_months BETWEEN 1 AND 60",
            name="tenant_rental_profiles_duration_check",
        ),
        CheckConstraint(
            "(consent_version IS NULL AND consented_at IS NULL) OR "
            "(consent_version IS NOT NULL AND consented_at IS NOT NULL)",
            name="tenant_rental_profiles_consent_pair_check",
        ),
        CheckConstraint(
            "participation_status = 'inactive' OR "
            "(consent_version IS NOT NULL AND consented_at IS NOT NULL)",
            name="tenant_rental_profiles_participation_consent_check",
        ),
        UniqueConstraint(
            "tenant_id",
            name="tenant_rental_profiles_tenant_id_key",
        ),
        Index(
            "tenant_rental_profiles_status_consent_idx",
            "participation_status",
            "consent_version",
        ),
        Index(
            "tenant_rental_profiles_created_at_idx",
            "created_at",
            "profile_id",
        ),
    )

    profile_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    tenant_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="tenant_rental_profiles_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    minimum_budget: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    maximum_budget: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    preferred_room_type: Mapped[str | None] = mapped_column(String(32))
    expected_move_in_date: Mapped[date | None] = mapped_column(Date)
    expected_duration_months: Mapped[int | None] = mapped_column(Integer)
    participation_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="inactive",
        server_default="inactive",
    )
    consent_version: Mapped[str | None] = mapped_column(String(32))
    consented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    tenant: Mapped[User] = relationship()
    preferred_locations: Mapped[list[Area]] = relationship(
        secondary=tenant_rental_profile_locations,
        lazy="selectin",
        order_by="Area.name",
    )
    required_amenities: Mapped[list[Amenity]] = relationship(
        secondary=tenant_rental_profile_amenities,
        lazy="selectin",
        order_by="Amenity.name",
    )


from app.models.listing import Listing
