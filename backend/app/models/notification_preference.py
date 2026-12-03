from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_preferences_channel_check",
        ),
        CheckConstraint(
            "event_category IN "
            "('vacancy_match', 'saved_search', 'enquiry_updates', "
            "'viewing_updates', 'rental_interest_updates')",
            name="notification_preferences_category_check",
        ),
        CheckConstraint(
            "enabled = false OR consented_at IS NOT NULL",
            name="notification_preferences_consent_check",
        ),
        UniqueConstraint(
            "user_id",
            "event_category",
            "channel",
            name="notification_preferences_user_category_channel_key",
        ),
        Index(
            "notification_preferences_user_idx",
            "user_id",
            "event_category",
            "channel",
        ),
    )

    preference_id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="notification_preferences_user_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    event_category: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    consented_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )


class NotificationPreferenceChange(Base):
    __tablename__ = "notification_preference_changes"
    __table_args__ = (
        CheckConstraint(
            "event_category IN "
            "('vacancy_match', 'saved_search', 'enquiry_updates', "
            "'viewing_updates', 'rental_interest_updates')",
            name="notification_preference_changes_category_check",
        ),
        CheckConstraint(
            "channel IN ('in_app', 'whatsapp')",
            name="notification_preference_changes_channel_check",
        ),
        CheckConstraint(
            "consent_action IN ('granted', 'withdrawn')",
            name="notification_preference_changes_action_check",
        ),
        Index(
            "notification_preference_changes_user_changed_idx",
            "user_id",
            "changed_at",
        ),
        Index(
            "notification_preference_changes_search_changed_idx",
            "saved_search_id",
            "changed_at",
        ),
    )

    change_id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="notification_preference_changes_user_id_fkey",
            ondelete="SET NULL",
        ),
    )
    saved_search_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "saved_searches.saved_search_id",
            name="notification_preference_changes_saved_search_id_fkey",
            ondelete="SET NULL",
        ),
    )
    event_category: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    consent_action: Mapped[str] = mapped_column(String(16), nullable=False)
    consented_at: Mapped[datetime | None] = mapped_column(DateTime)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
