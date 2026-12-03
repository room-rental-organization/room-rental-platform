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
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AbuseIndicator(Base):
    __tablename__ = "abuse_indicators"
    __table_args__ = (
        CheckConstraint(
            "signal_type IN ('repeated_reports', 'listing_activity', "
            "'failed_authentication', 'frequent_enquiries', "
            "'duplicate_enquiries', 'contact_sharing_attempts', "
            "'unusual_admin_activity')",
            name="abuse_indicators_signal_type_check",
        ),
        CheckConstraint(
            "priority IN ('normal', 'high', 'urgent')",
            name="abuse_indicators_priority_check",
        ),
        CheckConstraint(
            "status IN ('open', 'investigating', 'false_positive', "
            "'confirmed', 'resolved')",
            name="abuse_indicators_status_check",
        ),
        CheckConstraint(
            "observation_count >= threshold AND threshold > 1 "
            "AND window_minutes > 0",
            name="abuse_indicators_threshold_check",
        ),
        UniqueConstraint(
            "signal_type",
            "subject_type",
            "subject_id",
            "window_start",
            name="abuse_indicators_window_subject_key",
        ),
        Index(
            "abuse_indicators_status_created_idx",
            "status",
            "priority",
            "created_at",
        ),
        Index(
            "abuse_indicators_subject_idx",
            "subject_type",
            "subject_id",
            "last_detected_at",
        ),
    )

    indicator_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    signal_type: Mapped[str] = mapped_column(String(48), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(24), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(128), nullable=False)
    related_resource_type: Mapped[str | None] = mapped_column(String(32))
    related_resource_id: Mapped[str | None] = mapped_column(String(128))
    observation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="normal",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="open",
    )
    assigned_admin_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="abuse_indicators_assigned_admin_user_id_fkey",
            ondelete="SET NULL",
        ),
    )
    resolution_note: Mapped[str | None] = mapped_column(Text)
    resolved_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="abuse_indicators_resolved_by_user_id_fkey",
            ondelete="SET NULL",
        ),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    first_detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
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


class AbuseIndicatorHistory(Base):
    __tablename__ = "abuse_indicator_history"
    __table_args__ = (
        CheckConstraint(
            "action IN ('assigned', 'status_changed', 'note_added')",
            name="abuse_indicator_history_action_check",
        ),
        Index(
            "abuse_indicator_history_created_idx",
            "indicator_id",
            "created_at",
            "history_id",
        ),
    )

    history_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    indicator_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "abuse_indicators.indicator_id",
            name="abuse_indicator_history_indicator_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    actor_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="abuse_indicator_history_actor_user_id_fkey",
        ),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
