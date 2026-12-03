from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.notification_worker_heartbeat import (
    NotificationWorkerHeartbeat,
)
from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.schemas.notification_operations import (
    FailedNotificationResponse,
    AdminNotificationResponse,
    AdminNotificationOutboxEventResponse,
    NotificationDeliveryAttemptResponse,
    NotificationWorkerHealthResponse,
    NotificationWorkerInstanceResponse,
    NotificationWorkerMetricsResponse,
)


class NotificationOperationsService:
    MAX_WORKERS_IN_METRICS = 20

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_worker_health(
        self,
        *,
        now: datetime | None = None,
    ) -> NotificationWorkerHealthResponse:
        latest = self._db.scalar(
            select(NotificationWorkerHeartbeat)
            .order_by(NotificationWorkerHeartbeat.heartbeat_at.desc())
            .limit(1),
        )
        if latest is None:
            return NotificationWorkerHealthResponse(
                status="unavailable",
                heartbeat_at=None,
            )
        current_time = now or self._now()
        timeout = get_settings().notification_worker_heartbeat_timeout_seconds
        is_healthy = (
            latest.status == "running"
            and latest.heartbeat_at
            >= current_time - timedelta(seconds=timeout)
        )
        return NotificationWorkerHealthResponse(
            status="healthy" if is_healthy else "stale",
            heartbeat_at=latest.heartbeat_at,
        )

    def get_metrics(
        self,
        *,
        now: datetime | None = None,
    ) -> NotificationWorkerMetricsResponse:
        current_time = now or self._now()
        due_filter = and_(
            RentalInterestNotification.whatsapp_delivery_status == "pending",
            RentalInterestNotification.scheduled_at <= current_time,
            or_(
                RentalInterestNotification.whatsapp_next_attempt_at.is_(None),
                RentalInterestNotification.whatsapp_next_attempt_at
                <= current_time,
            ),
        )
        due_count = int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(due_filter),
            )
            or 0,
        )
        processing_count = int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(
                    RentalInterestNotification.status == "processing",
                ),
            )
            or 0,
        )
        failed_count = int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(
                    or_(
                        RentalInterestNotification.status == "failed",
                        RentalInterestNotification.whatsapp_delivery_status
                        == "failed",
                    ),
                ),
            )
            or 0,
        )
        pending_count = int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(RentalInterestNotification.status == "pending"),
            )
            or 0,
        )
        successful_count = int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(RentalInterestNotification.status == "sent"),
            )
            or 0,
        )
        processing_timeout = get_settings().notification_processing_timeout_seconds
        recent_attempt_cutoff = current_time - timedelta(minutes=15)
        operational_counts = self._db.execute(
            select(
                select(
                    func.count(
                        RentalInterestNotification.notification_id,
                    ),
                )
                .where(
                    RentalInterestNotification.status == "processing",
                    or_(
                        RentalInterestNotification.processing_at.is_(None),
                        RentalInterestNotification.processing_at
                        < current_time
                        - timedelta(seconds=processing_timeout),
                    ),
                )
                .scalar_subquery(),
                select(
                    func.count(
                        NotificationDeliveryAttempt.delivery_attempt_id,
                    ),
                )
                .where(
                    NotificationDeliveryAttempt.outcome == "failed",
                    NotificationDeliveryAttempt.attempted_at
                    >= recent_attempt_cutoff,
                )
                .scalar_subquery(),
                select(
                    func.count(
                        NotificationDeliveryAttempt.delivery_attempt_id,
                    ),
                )
                .where(
                    NotificationDeliveryAttempt.attempted_at
                    >= recent_attempt_cutoff,
                )
                .scalar_subquery(),
            ),
        ).one()
        channel_counts = self._db.execute(
            select(
                NotificationDeliveryAttempt.channel,
                NotificationDeliveryAttempt.outcome,
                func.count(NotificationDeliveryAttempt.delivery_attempt_id),
            )
            .group_by(
                NotificationDeliveryAttempt.channel,
                NotificationDeliveryAttempt.outcome,
            ),
        ).all()
        channel_totals: dict[str, dict[str, int]] = {}
        for channel, outcome, count in channel_counts:
            totals = channel_totals.setdefault(
                channel,
                {"attempts": 0, "success": 0, "failed": 0, "pending": 0},
            )
            totals["attempts"] += count
            totals[outcome] += count
        channel_performance = [
            {
                "channel": channel,
                "attempts": counts["attempts"],
                "succeeded": counts["success"],
                "failed": counts["failed"],
                "pending": counts["pending"],
                "success_rate": (
                    counts["success"] / counts["attempts"]
                    if counts["attempts"]
                    else 0.0
                ),
            }
            for channel, counts in sorted(channel_totals.items())
        ]
        failure_reasons = self._db.execute(
            select(
                NotificationDeliveryAttempt.error_details,
                func.count(NotificationDeliveryAttempt.delivery_attempt_id),
            )
            .where(
                NotificationDeliveryAttempt.outcome == "failed",
                NotificationDeliveryAttempt.error_details.is_not(None),
            )
            .group_by(NotificationDeliveryAttempt.error_details)
            .order_by(
                func.count(
                    NotificationDeliveryAttempt.delivery_attempt_id,
                ).desc(),
                NotificationDeliveryAttempt.error_details,
            )
            .limit(10),
        ).all()
        outbox_status_counts = dict(
            self._db.execute(
                select(
                    NotificationOutboxEvent.status,
                    func.count(NotificationOutboxEvent.outbox_event_id),
                ).group_by(NotificationOutboxEvent.status),
            ).all(),
        )
        oldest_due = self._db.scalar(
            select(func.min(RentalInterestNotification.scheduled_at))
            .where(due_filter),
        )
        oldest_due_age_seconds = (
            max(0, int((current_time - oldest_due).total_seconds()))
            if oldest_due is not None
            else None
        )
        heartbeats = self._db.scalars(
            select(NotificationWorkerHeartbeat)
            .order_by(
                NotificationWorkerHeartbeat.heartbeat_at.desc(),
                NotificationWorkerHeartbeat.worker_id,
            )
            .limit(self.MAX_WORKERS_IN_METRICS),
        ).all()
        timeout = get_settings().notification_worker_heartbeat_timeout_seconds
        workers = [
            NotificationWorkerInstanceResponse(
                worker_id=heartbeat.worker_id,
                status=(
                    heartbeat.status
                    if heartbeat.status != "running"
                    or heartbeat.heartbeat_at
                    >= current_time - timedelta(seconds=timeout)
                    else "stale"
                ),
                started_at=heartbeat.started_at,
                heartbeat_at=heartbeat.heartbeat_at,
                stopped_at=heartbeat.stopped_at,
                processed_events=heartbeat.processed_events,
                notifications_sent=heartbeat.notifications_sent,
                notifications_failed=heartbeat.notifications_failed,
                notifications_recovered=heartbeat.notifications_recovered,
                last_error=heartbeat.last_error,
            )
            for heartbeat in heartbeats
        ]
        return NotificationWorkerMetricsResponse(
            due_notifications=due_count,
            processing_notifications=processing_count,
            failed_notifications=failed_count,
            oldest_due_at=oldest_due,
            oldest_due_age_seconds=oldest_due_age_seconds,
            workers=workers,
            pending_notifications=pending_count,
            successfully_delivered_notifications=successful_count,
            channel_performance=channel_performance,
            common_failure_reasons=[
                {"reason": reason, "count": count}
                for reason, count in failure_reasons
            ],
            pending_outbox_events=outbox_status_counts.get("pending", 0),
            processing_outbox_events=outbox_status_counts.get(
                "processing",
                0,
            ),
            failed_outbox_events=outbox_status_counts.get("failed", 0),
            stuck_processing_notifications=int(operational_counts[0] or 0),
            failed_delivery_attempts_15m=int(operational_counts[1] or 0),
            delivery_attempts_15m=int(operational_counts[2] or 0),
        )

    def list_failed_notifications(
        self,
        *,
        limit: int,
        offset: int,
    ) -> list[FailedNotificationResponse]:
        notifications = self._db.scalars(
            select(RentalInterestNotification)
            .options(
                selectinload(
                    RentalInterestNotification.delivery_attempts,
                ),
            )
            .where(
                or_(
                    RentalInterestNotification.status == "failed",
                    RentalInterestNotification.whatsapp_delivery_status
                    == "failed",
                ),
            )
            .order_by(
                RentalInterestNotification.created_at.desc(),
                RentalInterestNotification.notification_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            FailedNotificationResponse(
                notification_id=notification.notification_id,
                event_type=notification.event_type,
                notification_type=notification.notification_type,
                status=notification.status,
                whatsapp_delivery_status=(
                    notification.whatsapp_delivery_status
                ),
                scheduled_at=notification.scheduled_at,
                created_at=notification.created_at,
                attempts=notification.whatsapp_attempts,
                last_error=notification.last_error,
                delivery_attempts=self._attempt_responses(notification),
            )
            for notification in notifications
        ]

    def list_notifications(
        self,
        *,
        status_filter: str | None,
        limit: int,
        offset: int,
    ) -> list[AdminNotificationResponse]:
        statement = select(RentalInterestNotification).options(
            selectinload(RentalInterestNotification.delivery_attempts),
        )
        if status_filter is not None:
            statement = statement.where(
                RentalInterestNotification.status == status_filter,
            )
        notifications = self._db.scalars(
            statement.order_by(
                RentalInterestNotification.created_at.desc(),
                RentalInterestNotification.notification_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AdminNotificationResponse(
                notification_id=notification.notification_id,
                event_type=notification.event_type,
                notification_type=notification.notification_type,
                status=notification.status,
                in_app_visible=notification.in_app_visible,
                whatsapp_delivery_status=(
                    notification.whatsapp_delivery_status
                ),
                scheduled_at=notification.scheduled_at,
                created_at=notification.created_at,
                sent_at=notification.sent_at,
                attempts=notification.whatsapp_attempts,
                last_error=notification.last_error,
                delivery_attempts=self._attempt_responses(notification),
            )
            for notification in notifications
        ]

    def list_outbox_events(
        self,
        *,
        status_filter: str | None,
        limit: int,
        offset: int,
    ) -> list[AdminNotificationOutboxEventResponse]:
        statement = select(NotificationOutboxEvent)
        if status_filter is not None:
            statement = statement.where(
                NotificationOutboxEvent.status == status_filter,
            )
        else:
            statement = statement.where(
                NotificationOutboxEvent.status.in_(
                    ("pending", "processing", "failed"),
                ),
            )
        events = self._db.scalars(
            statement.order_by(
                NotificationOutboxEvent.available_at,
                NotificationOutboxEvent.outbox_event_id,
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AdminNotificationOutboxEventResponse(
                outbox_event_id=event.outbox_event_id,
                event_type=event.event_type,
                status=event.status,
                available_at=event.available_at,
                created_at=event.created_at,
                attempts=event.attempts,
                failure_recorded=event.last_error is not None,
            )
            for event in events
        ]

    @staticmethod
    def _attempt_responses(
        notification: RentalInterestNotification,
    ) -> list[NotificationDeliveryAttemptResponse]:
        return [
            NotificationDeliveryAttemptResponse(
                channel=attempt.channel,
                attempt_number=attempt.attempt_number,
                outcome=attempt.outcome,
                provider_reference=attempt.provider_reference,
                provider_status=attempt.provider_status,
                provider_status_at=attempt.provider_status_at,
                error_details=attempt.error_details,
                attempted_at=attempt.attempted_at,
            )
            for attempt in notification.delivery_attempts
        ]

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)
