from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.listing import Listing
from app.models.user import User


class Vacancy(Base):
    __tablename__ = "vacancies"
    __table_args__ = (
        CheckConstraint(
            "status IN ('upcoming', 'open', 'paused', 'filled', "
            "'cancelled', 'expired')",
            name="vacancies_status_check",
        ),
        CheckConstraint(
            "monthly_rent > 0",
            name="vacancies_monthly_rent_check",
        ),
        CheckConstraint(
            "expires_at IS NULL OR expires_at >= availability_date",
            name="vacancies_expiry_date_check",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at",
            name="vacancies_completed_at_check",
        ),
        CheckConstraint(
            "(status IN ('filled', 'cancelled', 'expired') "
            "AND completed_at IS NOT NULL) OR "
            "(status IN ('upcoming', 'open', 'paused') "
            "AND completed_at IS NULL)",
            name="vacancies_terminal_status_check",
        ),
        UniqueConstraint(
            "vacancy_id",
            "listing_id",
            name="vacancies_vacancy_listing_key",
        ),
        Index(
            "vacancies_listing_status_idx",
            "listing_id",
            "status",
            "availability_date",
            "vacancy_id",
        ),
        Index(
            "vacancies_availability_status_idx",
            "availability_date",
            "status",
        ),
        Index(
            "vacancies_open_availability_listing_idx",
            "availability_date",
            "listing_id",
            postgresql_where=text("status = 'open'"),
            sqlite_where=text("status = 'open'"),
        ),
        Index(
            "vacancies_one_active_per_listing_idx",
            "listing_id",
            unique=True,
            postgresql_where=text(
                "status IN ('upcoming', 'open', 'paused')",
            ),
            sqlite_where=text(
                "status IN ('upcoming', 'open', 'paused')",
            ),
        ),
    )

    vacancy_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "listings.listing_id",
            name="vacancies_listing_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    availability_date: Mapped[date] = mapped_column(Date, nullable=False)
    monthly_rent: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="upcoming",
        server_default="upcoming",
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    listing: Mapped[Listing] = relationship(back_populates="vacancies")
    occupancy: Mapped[Occupancy | None] = relationship(
        back_populates="vacancy",
        uselist=False,
        cascade="save-update, merge",
    )
    events: Mapped[list[VacancyLifecycleEvent]] = relationship(
        back_populates="vacancy",
        cascade="save-update, merge",
        order_by="(VacancyLifecycleEvent.occurred_at, VacancyLifecycleEvent.event_id)",
    )


class Occupancy(Base):
    __tablename__ = "occupancies"
    __table_args__ = (
        UniqueConstraint(
            "vacancy_id",
            name="occupancies_vacancy_id_key",
        ),
        CheckConstraint(
            "move_out_date IS NULL OR move_out_date >= move_in_date",
            name="occupancies_move_out_date_check",
        ),
        CheckConstraint(
            "monthly_rent > 0",
            name="occupancies_monthly_rent_check",
        ),
        ForeignKeyConstraint(
            ["vacancy_id", "listing_id"],
            ["vacancies.vacancy_id", "vacancies.listing_id"],
            name="occupancies_vacancy_listing_fkey",
        ),
        Index(
            "occupancies_listing_move_in_idx",
            "listing_id",
            "move_in_date",
            "occupancy_id",
        ),
        Index(
            "occupancies_tenant_move_in_idx",
            "tenant_id",
            "move_in_date",
            "occupancy_id",
        ),
        Index(
            "occupancies_tenant_created_idx",
            "tenant_id",
            "created_at",
            "occupancy_id",
        ),
    )

    occupancy_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    vacancy_id: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        unique=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "listings.listing_id",
            name="occupancies_listing_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    tenant_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="occupancies_tenant_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    move_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    move_out_date: Mapped[date | None] = mapped_column(Date)
    monthly_rent: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    vacancy: Mapped[Vacancy] = relationship(back_populates="occupancy")
    listing: Mapped[Listing] = relationship(overlaps="occupancy,vacancy")
    tenant: Mapped[User] = relationship()


class VacancyLifecycleEvent(Base):
    __tablename__ = "vacancy_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('created', 'opened', 'paused', 'resumed', "
            "'updated', 'filled', 'cancelled', 'expired')",
            name="vacancy_events_type_check",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN "
            "('upcoming', 'open', 'paused', 'filled', 'cancelled', 'expired')",
            name="vacancy_events_previous_status_check",
        ),
        CheckConstraint(
            "new_status IN "
            "('upcoming', 'open', 'paused', 'filled', 'cancelled', 'expired')",
            name="vacancy_events_new_status_check",
        ),
        CheckConstraint(
            "actor_type IN ('user', 'system')",
            name="vacancy_events_actor_type_check",
        ),
        CheckConstraint(
            "(actor_type = 'user' AND actor_user_id IS NOT NULL) OR "
            "(actor_type = 'system' AND actor_user_id IS NULL)",
            name="vacancy_events_actor_identity_check",
        ),
        Index(
            "vacancy_events_vacancy_time_idx",
            "vacancy_id",
            "occurred_at",
            "event_id",
        ),
        Index(
            "vacancy_events_type_occurred_idx",
            "event_type",
            "occurred_at",
            "vacancy_id",
        ),
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    vacancy_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancies.vacancy_id",
            name="vacancy_events_vacancy_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(16))
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="user",
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="vacancy_events_actor_user_id_fkey",
            ondelete="RESTRICT",
        ),
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    event_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    vacancy: Mapped[Vacancy] = relationship(back_populates="events")
