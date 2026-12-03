import logging
import socket
import threading
import time
from datetime import datetime, timezone
from os import getpid
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.observability import correlation_scope
from app.db.session import get_session_factory
from app.models.notification_worker_heartbeat import (
    NotificationWorkerHeartbeat,
)
from app.services.notification_outbox_service import NotificationOutboxService
from app.services.rental_interest_notification_service import (
    NotificationService,
)


logger = logging.getLogger(__name__)


class NotificationWorker:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session] | None = None,
        worker_id: str | None = None,
        poll_interval_seconds: float | None = None,
    ) -> None:
        self._session_factory = session_factory or get_session_factory()
        self.worker_id = worker_id or (
            f"{socket.gethostname()}:{getpid()}:{uuid4().hex[:12]}"
        )[:128]
        self._poll_interval_seconds = (
            poll_interval_seconds
            if poll_interval_seconds is not None
            else get_settings().notification_worker_poll_interval_seconds
        )
        self._processed_events = 0
        self._notifications_sent = 0
        self._notifications_failed = 0
        self._notifications_recovered = 0
        self._last_error: str | None = None

    def run(self, stop_event: threading.Event) -> None:
        started_at = self._now()
        self._write_heartbeat("running", started_at=started_at)
        logger.info(
            "Notification worker started",
            extra={
                "event_name": "notification_worker_started",
                "worker_id": self.worker_id,
            },
        )
        try:
            while not stop_event.is_set():
                did_work = False
                try:
                    did_work = self.run_once()
                    self._last_error = None
                except (SQLAlchemyError, RuntimeError) as exc:
                    self._last_error = type(exc).__name__
                    logger.error(
                        "Notification worker iteration failed (%s)",
                        self._last_error,
                        extra={
                            "event_name": "notification_worker_iteration_failed",
                            "worker_id": self.worker_id,
                            "failure_type": self._last_error,
                        },
                    )

                self._write_heartbeat("running", started_at=started_at)
                if not did_work:
                    stop_event.wait(self._poll_interval_seconds)
        finally:
            self._write_heartbeat(
                "stopped",
                started_at=started_at,
                stopped_at=self._now(),
            )
            logger.info(
                "Notification worker stopped",
                extra={
                    "event_name": "notification_worker_stopped",
                    "worker_id": self.worker_id,
                },
            )

    def run_once(self) -> bool:
        with correlation_scope():
            return self._run_once()

    def _run_once(self) -> bool:
        started_at = time.perf_counter()
        try:
            with self._session_factory() as db:
                event_count = NotificationOutboxService(
                    db,
                ).process_pending_events()
                if NotificationOutboxService(db).has_due_events():
                    self._processed_events += event_count
                    self._write_heartbeat_with_session(db, "running")
                    did_work = event_count > 0
                else:
                    notification_service = NotificationService(db)
                    sent_count = notification_service.deliver_pending_whatsapp()
                    delivery_metrics = notification_service.last_batch_metrics
                    self._processed_events += event_count
                    self._notifications_sent += sent_count
                    self._notifications_failed += delivery_metrics.failed
                    self._notifications_recovered += delivery_metrics.recovered
                    self._write_heartbeat_with_session(db, "running")
                    did_work = bool(
                        event_count
                        or delivery_metrics.claimed
                        or delivery_metrics.recovered
                        or delivery_metrics.failed
                    )
        except Exception as exc:
            logger.error(
                "Notification worker batch failed",
                extra={
                    "event_name": "notification_worker_batch_failed",
                    "worker_id": self.worker_id,
                    "failure_type": type(exc).__name__,
                    "duration_ms": round(
                        (time.perf_counter() - started_at) * 1000,
                        2,
                    ),
                },
            )
            raise

        logger.info(
            "Notification worker batch completed",
            extra={
                "event_name": "notification_worker_batch_completed",
                "worker_id": self.worker_id,
                "duration_ms": round(
                    (time.perf_counter() - started_at) * 1000,
                    2,
                ),
                "outcome": "worked" if did_work else "idle",
            },
        )
        return did_work

    def _write_heartbeat(
        self,
        status: str,
        *,
        started_at: datetime | None = None,
        stopped_at: datetime | None = None,
    ) -> None:
        with self._session_factory() as db:
            self._write_heartbeat_with_session(
                db,
                status,
                started_at=started_at,
                stopped_at=stopped_at,
            )

    def _write_heartbeat_with_session(
        self,
        db: Session,
        status: str,
        *,
        started_at: datetime | None = None,
        stopped_at: datetime | None = None,
    ) -> None:
        heartbeat = db.get(NotificationWorkerHeartbeat, self.worker_id)
        now = self._now()
        if heartbeat is None:
            heartbeat = NotificationWorkerHeartbeat(
                worker_id=self.worker_id,
                status=status,
                started_at=started_at or now,
                heartbeat_at=now,
            )
            db.add(heartbeat)
        heartbeat.status = status
        heartbeat.heartbeat_at = now
        heartbeat.stopped_at = stopped_at
        heartbeat.processed_events = self._processed_events
        heartbeat.notifications_sent = self._notifications_sent
        heartbeat.notifications_failed = self._notifications_failed
        heartbeat.notifications_recovered = self._notifications_recovered
        heartbeat.last_error = self._last_error
        db.commit()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)
