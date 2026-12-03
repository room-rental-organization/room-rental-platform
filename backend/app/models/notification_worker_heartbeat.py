from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationWorkerHeartbeat(Base):
    __tablename__ = "notification_worker_heartbeats"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'stopping', 'stopped')",
            name="notification_worker_heartbeats_status_check",
        ),
        CheckConstraint(
            "processed_events >= 0 AND notifications_sent >= 0 "
            "AND notifications_failed >= 0 AND notifications_recovered >= 0",
            name="notification_worker_heartbeats_metrics_check",
        ),
        Index(
            "notification_worker_heartbeats_latest_idx",
            "heartbeat_at",
            "status",
        ),
    )

    worker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(
        String(12),
        nullable=False,
        default="running",
        server_default="running",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime)
    processed_events: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    notifications_sent: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    notifications_failed: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    notifications_recovered: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    last_error: Mapped[str | None] = mapped_column(String(64))
