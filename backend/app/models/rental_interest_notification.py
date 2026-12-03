from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.notification_digest_item import NotificationDigestItem


class RentalInterestNotification(Base):
    __tablename__ = "rental_interest_notifications"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('interest_registered', 'interest_status_updated', "
            "'interest_promoted', 'interest_expired', 'opportunity_closed', "
            "'interest_withdrawn', 'saved_search_match', 'vacancy_match', "
            "'vacancy_updated', 'enquiry_updated', 'viewing_updated')",
            name="rental_interest_notifications_event_type_check",
        ),
        CheckConstraint(
            "whatsapp_delivery_status IN ('pending', 'sending', 'sent', "
            "'failed', 'skipped')",
            name="rental_interest_notifications_whatsapp_status_check",
        ),
        CheckConstraint(
            "whatsapp_attempts BETWEEN 0 AND 3",
            name="rental_interest_notifications_whatsapp_attempts_check",
        ),
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'failed', "
            "'cancelled')",
            name="rental_interest_notifications_status_check",
        ),
        UniqueConstraint(
            "recipient_user_id",
            "event_key",
            name="rental_interest_notifications_recipient_event_key",
        ),
        Index(
            "rental_interest_notifications_recipient_created_idx",
            "recipient_user_id",
            "created_at",
        ),
        Index(
            "rental_interest_notifications_whatsapp_status_idx",
            "whatsapp_delivery_status",
            "created_at",
        ),
        Index(
            "rental_interest_notifications_whatsapp_due_idx",
            "whatsapp_delivery_status",
            "whatsapp_next_attempt_at",
            "created_at",
        ),
        Index(
            "rental_interest_notifications_status_schedule_idx",
            "status",
            "scheduled_at",
        ),
        Index(
            "rental_interest_notifications_type_created_idx",
            "notification_type",
            "created_at",
        ),
        Index(
            "rental_interest_notifications_created_at_idx",
            "created_at",
            "notification_id",
        ),
        Index(
            "rental_interest_notifications_contact_request_idx",
            "contact_request_id",
        ),
        Index(
            "rental_interest_notifications_lead_idx",
            "lead_id",
        ),
        Index(
            "rental_interest_notifications_digest_key_idx",
            "digest_key",
            unique=True,
        ),
    )

    notification_id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )
    recipient_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="rental_interest_notifications_recipient_user_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    interest_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "rental_interests.interest_id",
            name="rental_interest_notifications_interest_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=True,
    )
    listing_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "listings.listing_id",
            name="rental_interest_notifications_listing_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=True,
    )
    vacancy_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancies.vacancy_id",
            name="rental_interest_notifications_vacancy_id_fkey",
            ondelete="SET NULL",
        ),
    )
    tenant_profile_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "tenant_rental_profiles.profile_id",
            name="rental_interest_notifications_tenant_profile_id_fkey",
            ondelete="SET NULL",
        ),
    )
    saved_search_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "saved_searches.saved_search_id",
            name="rental_interest_notifications_saved_search_id_fkey",
            ondelete="SET NULL",
        ),
    )
    contact_request_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "contact_requests.request_id",
            name="rental_interest_notifications_contact_request_id_fkey",
            ondelete="SET NULL",
        ),
    )
    lead_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "leads.lead_id",
            name="rental_interest_notifications_lead_id_fkey",
            ondelete="SET NULL",
        ),
    )
    in_app_visible: Mapped[bool] = mapped_column(
        default=True,
        server_default="true",
        nullable=False,
    )
    event_key: Mapped[str] = mapped_column(String(160), nullable=False)
    digest_key: Mapped[str | None] = mapped_column(String(160))
    digest_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    notification_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="general",
        server_default="general",
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    processing_at: Mapped[datetime | None] = mapped_column(DateTime)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    whatsapp_delivery_status: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        server_default="skipped",
    )
    whatsapp_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    whatsapp_attempts: Mapped[int] = mapped_column(
        default=0,
        server_default="0",
        nullable=False,
    )
    whatsapp_next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    last_error: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)

    delivery_attempts: Mapped[list[NotificationDeliveryAttempt]] = relationship(
        back_populates="notification",
        cascade="all, delete-orphan",
        order_by="NotificationDeliveryAttempt.attempt_number",
    )
    digest_items: Mapped[list[NotificationDigestItem]] = relationship(
        back_populates="notification",
        cascade="all, delete-orphan",
        order_by="NotificationDigestItem.item_id",
    )


class NotificationDeliveryAttempt(Base):
    __tablename__ = "notification_delivery_attempts"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_delivery_attempts_channel_check",
        ),
        CheckConstraint(
            "outcome IN ('pending', 'success', 'failed')",
            name="notification_delivery_attempts_outcome_check",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="notification_delivery_attempts_attempt_number_check",
        ),
        CheckConstraint(
            "provider_status IS NULL OR provider_status IN "
            "('pending', 'sent', 'delivered', 'read', 'failed')",
            name="notification_delivery_attempts_provider_status_check",
        ),
        UniqueConstraint(
            "notification_id",
            "channel",
            "attempt_number",
            name="notification_delivery_attempts_notification_channel_attempt_key",
        ),
        Index(
            "notification_delivery_attempts_status_time_idx",
            "outcome",
            "attempted_at",
        ),
        Index(
            "notification_delivery_attempts_attempted_at_idx",
            "attempted_at",
            "delivery_attempt_id",
        ),
        Index(
            "notification_delivery_attempts_provider_reference_idx",
            "provider_reference",
        ),
    )

    delivery_attempt_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    notification_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "rental_interest_notifications.notification_id",
            name="notification_delivery_attempts_notification_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    provider_reference: Mapped[str | None] = mapped_column(String(255))
    provider_status: Mapped[str | None] = mapped_column(String(16))
    provider_status_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_details: Mapped[str | None] = mapped_column(String(255))
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )

    notification: Mapped[RentalInterestNotification] = relationship(
        back_populates="delivery_attempts",
    )
