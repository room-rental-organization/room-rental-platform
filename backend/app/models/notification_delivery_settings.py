from datetime import datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Time,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationDeliverySettings(Base):
    __tablename__ = "notification_delivery_settings"
    __table_args__ = (
        CheckConstraint(
            "saved_search_frequency IN ('immediate', 'daily')",
            name="notification_delivery_settings_frequency_check",
        ),
        CheckConstraint(
            "quiet_hours_enabled = false OR "
            "(quiet_hours_start IS NOT NULL AND "
            "quiet_hours_end IS NOT NULL AND "
            "quiet_hours_start != quiet_hours_end)",
            name="notification_delivery_settings_quiet_hours_check",
        ),
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="notification_delivery_settings_user_id_fkey",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="UTC",
        server_default="UTC",
    )
    saved_search_frequency: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        default="immediate",
        server_default="immediate",
    )
    quiet_hours_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    quiet_hours_start: Mapped[time | None] = mapped_column(Time)
    quiet_hours_end: Mapped[time | None] = mapped_column(Time)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
