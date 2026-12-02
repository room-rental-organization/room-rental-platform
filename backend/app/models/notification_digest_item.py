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
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class NotificationDigestItem(Base):
    __tablename__ = "notification_digest_items"
    __table_args__ = (
        CheckConstraint(
            "listing_id IS NOT NULL OR vacancy_id IS NOT NULL",
            name="notification_digest_items_resource_check",
        ),
        UniqueConstraint(
            "source_key",
            name="notification_digest_items_source_key",
        ),
        Index(
            "notification_digest_items_notification_idx",
            "notification_id",
        ),
    )

    item_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    notification_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "rental_interest_notifications.notification_id",
            name="notification_digest_items_notification_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    outbox_event_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "notification_outbox_events.outbox_event_id",
            name="notification_digest_items_outbox_event_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    saved_search_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "saved_searches.saved_search_id",
            name="notification_digest_items_saved_search_id_fkey",
            ondelete="SET NULL",
        ),
    )
    listing_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "listings.listing_id",
            name="notification_digest_items_listing_id_fkey",
            ondelete="SET NULL",
        ),
    )
    vacancy_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancies.vacancy_id",
            name="notification_digest_items_vacancy_id_fkey",
            ondelete="SET NULL",
        ),
    )
    source_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )

    notification = relationship(
        "RentalInterestNotification",
        back_populates="digest_items",
    )
