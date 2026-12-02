from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.abuse_indicator import AbuseIndicator
from app.models.report import Report
from app.models.security_audit import SecurityAuditEvent


class AbuseMonitoringService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._settings = get_settings()

    def evaluate_event(self, event: SecurityAuditEvent) -> None:
        self._db.flush()
        occurred_at = event.created_at or datetime.now(timezone.utc)
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=timezone.utc)

        if event.action_type == "report.created":
            self._evaluate_report(event, occurred_at)
        elif event.action_type in {"listing.created", "listing.updated"}:
            self._evaluate_listing_activity(event, occurred_at)
        elif event.action_type == "auth.login_failed":
            self._evaluate_failed_authentication(event, occurred_at)
        elif event.action_type == "contact_request.created":
            self._evaluate_frequent_enquiries(event, occurred_at)
        elif event.action_type == "contact_request.duplicate_attempt":
            self._evaluate_duplicate_enquiries(event, occurred_at)
        elif event.action_type == "conversation.contact_share_blocked":
            self._evaluate_contact_sharing(event, occurred_at)

        if "admin" in event.actor_role.split(",") and event.actor_user_id is not None:
            self._evaluate_admin_activity(event, occurred_at)

    def _evaluate_report(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        try:
            report_id = int(event.resource_id or "")
        except ValueError:
            return
        report = self._db.get(Report, report_id)
        if report is None:
            return
        if report.target_user_id is not None:
            subject_type, subject_id = "user", report.target_user_id
            condition = Report.target_user_id == report.target_user_id
        elif report.listing_id is not None:
            subject_type, subject_id = "listing", report.listing_id
            condition = Report.listing_id == report.listing_id
        else:
            return
        threshold = self._settings.abuse_repeated_reports_threshold
        window_minutes = self._settings.abuse_repeated_reports_window_minutes
        count = self._db.scalar(
            select(func.count(Report.report_id)).where(
                condition,
                Report.created_at >= occurred_at - timedelta(
                    minutes=window_minutes,
                ),
                Report.created_at <= occurred_at,
            ),
        ) or 0
        self._upsert_if_threshold(
            signal_type="repeated_reports",
            subject_type=subject_type,
            subject_id=str(subject_id),
            related_resource_type="report",
            related_resource_id=str(report.report_id),
            observation_count=int(count),
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_listing_activity(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.actor_user_id is None:
            return
        threshold = self._settings.abuse_listing_activity_threshold
        window_minutes = self._settings.abuse_listing_activity_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            action_types=("listing.created", "listing.updated"),
            actor_user_id=event.actor_user_id,
        )
        self._upsert_if_threshold(
            signal_type="listing_activity",
            subject_type="user",
            subject_id=str(event.actor_user_id),
            related_resource_type="listing",
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_failed_authentication(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.resource_type != "user" or event.resource_id is None:
            return
        threshold = self._settings.abuse_failed_login_threshold
        window_minutes = self._settings.abuse_failed_login_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            action_types=("auth.login_failed",),
            resource_type="user",
            resource_id=event.resource_id,
        )
        self._upsert_if_threshold(
            signal_type="failed_authentication",
            subject_type="user",
            subject_id=event.resource_id,
            related_resource_type="user",
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_frequent_enquiries(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.actor_user_id is None:
            return
        threshold = self._settings.abuse_frequent_enquiries_threshold
        window_minutes = self._settings.abuse_frequent_enquiries_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            action_types=("contact_request.created",),
            actor_user_id=event.actor_user_id,
        )
        self._upsert_if_threshold(
            signal_type="frequent_enquiries",
            subject_type="user",
            subject_id=str(event.actor_user_id),
            related_resource_type="listing",
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_duplicate_enquiries(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.actor_user_id is None or event.resource_id is None:
            return
        threshold = self._settings.abuse_duplicate_enquiries_threshold
        window_minutes = self._settings.abuse_duplicate_enquiries_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            action_types=("contact_request.duplicate_attempt",),
            actor_user_id=event.actor_user_id,
            resource_type="listing",
            resource_id=event.resource_id,
        )
        self._upsert_if_threshold(
            signal_type="duplicate_enquiries",
            subject_type="user",
            subject_id=str(event.actor_user_id),
            related_resource_type="listing",
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_contact_sharing(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.actor_user_id is None:
            return
        threshold = self._settings.abuse_contact_share_threshold
        window_minutes = self._settings.abuse_contact_share_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            action_types=("conversation.contact_share_blocked",),
            actor_user_id=event.actor_user_id,
        )
        self._upsert_if_threshold(
            signal_type="contact_sharing_attempts",
            subject_type="user",
            subject_id=str(event.actor_user_id),
            related_resource_type="conversation",
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _evaluate_admin_activity(
        self,
        event: SecurityAuditEvent,
        occurred_at: datetime,
    ) -> None:
        if event.actor_user_id is None:
            return
        threshold = self._settings.abuse_admin_activity_threshold
        window_minutes = self._settings.abuse_admin_activity_window_minutes
        count = self._count_events(
            occurred_at=occurred_at,
            window_minutes=window_minutes,
            actor_user_id=event.actor_user_id,
            actor_role="admin",
        )
        self._upsert_if_threshold(
            signal_type="unusual_admin_activity",
            subject_type="user",
            subject_id=str(event.actor_user_id),
            related_resource_type=event.resource_type,
            related_resource_id=event.resource_id,
            observation_count=count,
            threshold=threshold,
            window_minutes=window_minutes,
            occurred_at=occurred_at,
        )

    def _count_events(
        self,
        *,
        occurred_at: datetime,
        window_minutes: int,
        action_types: tuple[str, ...] | None = None,
        actor_user_id: int | None = None,
        actor_role: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
    ) -> int:
        statement = select(func.count(SecurityAuditEvent.event_id)).where(
            SecurityAuditEvent.created_at
            >= occurred_at - timedelta(minutes=window_minutes),
            SecurityAuditEvent.created_at <= occurred_at,
        )
        if action_types is not None:
            statement = statement.where(
                SecurityAuditEvent.action_type.in_(action_types),
            )
        if actor_user_id is not None:
            statement = statement.where(
                SecurityAuditEvent.actor_user_id == actor_user_id,
            )
        if actor_role is not None:
            statement = statement.where(
                SecurityAuditEvent.actor_role.contains(actor_role),
            )
        if resource_type is not None:
            statement = statement.where(
                SecurityAuditEvent.resource_type == resource_type,
            )
        if resource_id is not None:
            statement = statement.where(
                SecurityAuditEvent.resource_id == resource_id,
            )
        return int(self._db.scalar(statement) or 0)

    def _upsert_if_threshold(
        self,
        *,
        signal_type: str,
        subject_type: str,
        subject_id: str,
        related_resource_type: str | None,
        related_resource_id: str | None,
        observation_count: int,
        threshold: int,
        window_minutes: int,
        occurred_at: datetime,
    ) -> None:
        if observation_count < threshold:
            return
        window_start = self._window_start(occurred_at, window_minutes)
        priority = (
            "urgent"
            if observation_count >= threshold * 3
            else "high"
            if observation_count >= threshold * 2
            else "normal"
        )
        values = {
            "signal_type": signal_type,
            "subject_type": subject_type,
            "subject_id": subject_id,
            "related_resource_type": related_resource_type,
            "related_resource_id": related_resource_id,
            "observation_count": observation_count,
            "threshold": threshold,
            "window_minutes": window_minutes,
            "window_start": window_start,
            "priority": priority,
            "first_detected_at": occurred_at,
            "last_detected_at": occurred_at,
        }
        dialect_name = self._db.get_bind().dialect.name
        if dialect_name == "postgresql":
            insert = pg_insert(AbuseIndicator)
        elif dialect_name == "sqlite":
            insert = sqlite_insert(AbuseIndicator)
        else:
            raise RuntimeError(
                "Abuse indicators require a PostgreSQL or SQLite database.",
            )
        statement = insert.values(**values).on_conflict_do_update(
            index_elements=[
                AbuseIndicator.signal_type,
                AbuseIndicator.subject_type,
                AbuseIndicator.subject_id,
                AbuseIndicator.window_start,
            ],
            set_={
                "related_resource_type": related_resource_type,
                "related_resource_id": related_resource_id,
                "observation_count": observation_count,
                "threshold": threshold,
                "window_minutes": window_minutes,
                "priority": priority,
                "last_detected_at": occurred_at,
                "updated_at": occurred_at,
            },
        )
        self._db.execute(statement)

    @staticmethod
    def _window_start(occurred_at: datetime, window_minutes: int) -> datetime:
        seconds = window_minutes * 60
        timestamp = int(occurred_at.timestamp())
        bucket = timestamp - timestamp % seconds
        return datetime.fromtimestamp(bucket, tz=timezone.utc)
