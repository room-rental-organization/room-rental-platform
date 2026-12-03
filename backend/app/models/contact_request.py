from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Integer,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.vacancy_match_exposure import VacancyMatchExposure


class ContactRequest(Base):
    __tablename__ = "contact_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled', 'closed')",
            name="contact_requests_status_check",
        ),
        CheckConstraint(
            "(status = 'closed' AND closed_at IS NOT NULL "
            "AND closure_reason IS NOT NULL) OR status != 'closed'",
            name="contact_requests_closed_details_check",
        ),
        ForeignKeyConstraint(
            ["vacancy_id", "listing_id"],
            ["vacancies.vacancy_id", "vacancies.listing_id"],
            name="contact_requests_vacancy_listing_fkey",
        ),
        Index(
            "contact_requests_one_pending_per_tenant_listing_idx",
            "tenant_id",
            "listing_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index(
            "contact_requests_requested_at_idx",
            "requested_at",
            "request_id",
        ),
        Index(
            "contact_requests_tenant_requested_idx",
            "tenant_id",
            "requested_at",
            "request_id",
        ),
        Index(
            "contact_requests_tenant_vacancy_requested_idx",
            "tenant_id",
            "vacancy_id",
            "requested_at",
            "request_id",
        ),
        Index(
            "contact_requests_listing_requested_idx",
            "listing_id",
            "requested_at",
            "request_id",
        ),
        UniqueConstraint(
            "match_exposure_id",
            name="contact_requests_match_exposure_id_key",
        ),
    )

    request_id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("listings.listing_id", name="contact_requests_listing_id_fkey"),
        nullable=False,
    )
    vacancy_id: Mapped[int | None] = mapped_column(BigInteger)
    tenant_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.user_id", name="contact_requests_tenant_id_fkey"),
        nullable=False,
    )
    match_exposure_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancy_match_exposures.exposure_id",
            name="contact_requests_match_exposure_id_fkey",
            ondelete="SET NULL",
        ),
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="pending",
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    closure_reason: Mapped[str | None] = mapped_column(String(500))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    history: Mapped[list[ContactRequestHistory]] = relationship(
        back_populates="contact_request",
        cascade="all, delete-orphan",
        order_by="(ContactRequestHistory.changed_at, ContactRequestHistory.history_id)",
    )


class ContactRequestHistory(Base):
    __tablename__ = "contact_request_history"
    __table_args__ = (
        CheckConstraint(
            "from_status IS NULL OR from_status IN "
            "('pending', 'approved', 'rejected', 'cancelled', 'closed')",
            name="contact_request_history_from_status_check",
        ),
        CheckConstraint(
            "to_status IN ('pending', 'approved', 'rejected', 'cancelled', 'closed')",
            name="contact_request_history_to_status_check",
        ),
        Index(
            "contact_request_history_request_changed_idx",
            "request_id",
            "changed_at",
            "history_id",
        ),
        Index(
            "contact_request_history_actor_changed_idx",
            "actor_user_id",
            "changed_at",
        ),
    )

    history_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    request_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "contact_requests.request_id",
            name="contact_request_history_request_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="contact_request_history_actor_user_id_fkey",
            ondelete="SET NULL",
        ),
    )
    changed_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    reason: Mapped[str | None] = mapped_column(String(500))
    contact_request: Mapped[ContactRequest] = relationship(back_populates="history")
