from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationOutboxEvent(Base):
    __tablename__ = "notification_outbox_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('listing_approved', 'vacancy_available', "
            "'vacancy_updated', 'vacancy_closed', 'tenant_ready_to_move', "
            "'saved_search_match', 'vacancy_filled', 'enquiry_updated', "
            "'viewing_updated')",
            name="notification_outbox_events_event_type_check",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'processed', 'failed')",
            name="notification_outbox_events_status_check",
        ),
        CheckConstraint(
            "((event_type = 'listing_approved' AND listing_id IS NOT NULL "
            "AND vacancy_id IS NULL AND tenant_profile_id IS NULL "
            "AND saved_search_id IS NULL "
            "AND contact_request_history_id IS NULL AND lead_history_id IS NULL) "
            "OR (event_type IN ('vacancy_available', 'vacancy_updated', "
            "'vacancy_closed', 'vacancy_filled') AND vacancy_id IS NOT NULL "
            "AND listing_id IS NULL AND tenant_profile_id IS NULL "
            "AND saved_search_id IS NULL "
            "AND contact_request_history_id IS NULL AND lead_history_id IS NULL) "
            "OR (event_type = 'tenant_ready_to_move' "
            "AND tenant_profile_id IS NOT NULL AND listing_id IS NULL "
            "AND vacancy_id IS NULL AND saved_search_id IS NULL "
            "AND contact_request_history_id IS NULL AND lead_history_id IS NULL) "
            "OR (event_type = 'saved_search_match' AND vacancy_id IS NOT NULL "
            "AND saved_search_id IS NOT NULL AND listing_id IS NULL "
            "AND tenant_profile_id IS NULL "
            "AND contact_request_history_id IS NULL AND lead_history_id IS NULL) "
            "OR (event_type = 'enquiry_updated' "
            "AND contact_request_history_id IS NOT NULL AND listing_id IS NULL "
            "AND vacancy_id IS NULL AND tenant_profile_id IS NULL "
            "AND saved_search_id IS NULL AND lead_history_id IS NULL) "
            "OR (event_type = 'viewing_updated' AND lead_history_id IS NOT NULL "
            "AND listing_id IS NULL AND vacancy_id IS NULL "
            "AND tenant_profile_id IS NULL AND saved_search_id IS NULL "
            "AND contact_request_history_id IS NULL)) "
            "AND (vacancy_event_id IS NULL OR vacancy_id IS NOT NULL)",
            name="notification_outbox_events_aggregate_check",
        ),
        Index(
            "notification_outbox_events_pending_idx",
            "status",
            "available_at",
            "outbox_event_id",
        ),
        Index(
            "notification_outbox_events_vacancy_idx",
            "vacancy_id",
            "status",
        ),
        Index(
            "notification_outbox_events_profile_idx",
            "tenant_profile_id",
            "status",
        ),
        Index(
            "notification_outbox_events_saved_search_idx",
            "saved_search_id",
            "status",
        ),
        Index(
            "notification_outbox_events_contact_history_idx",
            "contact_request_history_id",
            "status",
        ),
        Index(
            "notification_outbox_events_lead_history_idx",
            "lead_history_id",
            "status",
        ),
    )

    outbox_event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    event_key: Mapped[str] = mapped_column(String(160), unique=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    listing_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "listings.listing_id",
            name="notification_outbox_events_listing_id_fkey",
            ondelete="CASCADE",
        ),
    )
    vacancy_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancies.vacancy_id",
            name="notification_outbox_events_vacancy_id_fkey",
            ondelete="CASCADE",
        ),
    )
    vacancy_event_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancy_events.event_id",
            name="notification_outbox_events_vacancy_event_id_fkey",
            ondelete="SET NULL",
        ),
    )
    tenant_profile_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "tenant_rental_profiles.profile_id",
            name="notification_outbox_events_tenant_profile_id_fkey",
            ondelete="CASCADE",
        ),
    )
    saved_search_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "saved_searches.saved_search_id",
            name="notification_outbox_events_saved_search_id_fkey",
            ondelete="CASCADE",
        ),
    )
    contact_request_history_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "contact_request_history.history_id",
            name="notification_outbox_events_contact_request_history_id_fkey",
            ondelete="CASCADE",
        ),
    )
    lead_history_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "lead_stage_history.history_id",
            name="notification_outbox_events_lead_history_id_fkey",
            ondelete="CASCADE",
        ),
    )
    status: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    delivery_frequency: Mapped[str | None] = mapped_column(String(12))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
