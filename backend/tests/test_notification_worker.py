import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from sqlalchemy import BigInteger, Column, Table, create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.models.notification_worker_heartbeat import (
    NotificationWorkerHeartbeat,
)
from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.repositories.rental_interest_notification_repository import (
    RentalInterestNotificationRepository,
)
from app.services.notification_worker import NotificationWorker


class NotificationClaimConcurrencyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_directory.name) / "notifications.sqlite"
        self.engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False, "timeout": 10},
        )
        stub_tables = []
        for model in (
            RentalInterestNotification,
            NotificationDeliveryAttempt,
        ):
            for foreign_key in model.__table__.foreign_keys:
                table_name, column_name = foreign_key.target_fullname.split(".")
                if table_name not in Base.metadata.tables:
                    stub_tables.append(
                        Table(
                            table_name,
                            Base.metadata,
                            Column(column_name, BigInteger, primary_key=True),
                        ),
                    )
        RentalInterestNotification.__table__.create(self.engine)
        NotificationDeliveryAttempt.__table__.create(self.engine)
        for table in stub_tables:
            Base.metadata.remove(table)
        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        with self.session_factory() as db:
            db.add(
                RentalInterestNotification(
                    notification_id=1,
                    recipient_user_id=6,
                    event_key="due-notification",
                    event_type="interest_registered",
                    title="Update",
                    body="Your request has an update.",
                    whatsapp_delivery_status="pending",
                    scheduled_at=datetime(2026, 12, 1, 10),
                    created_at=datetime(2026, 12, 1, 10),
                ),
            )
            db.add(
                RentalInterestNotification(
                    notification_id=2,
                    recipient_user_id=6,
                    event_key="future-notification",
                    event_type="interest_registered",
                    title="Future update",
                    body="This is scheduled for later.",
                    whatsapp_delivery_status="pending",
                    scheduled_at=datetime(2026, 12, 2, 10),
                    created_at=datetime(2026, 12, 1, 10),
                ),
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()
        self.temp_directory.cleanup()

    def test_worker_claims_only_notifications_due_by_schedule(self) -> None:
        now = datetime(2026, 12, 1, 12)
        with self.session_factory() as db:
            notification = RentalInterestNotificationRepository(
                db,
            ).get_next_pending_whatsapp(now)
            self.assertIsNotNone(notification)
            self.assertEqual(notification.notification_id, 1)
            self.assertEqual(
                notification.whatsapp_delivery_status,
                "sending",
            )
            db.commit()

        with self.session_factory() as db:
            second_claim = RentalInterestNotificationRepository(
                db,
            ).get_next_pending_whatsapp(now)
            self.assertIsNone(second_claim)

    def test_concurrent_workers_cannot_claim_the_same_notification(self) -> None:
        now = datetime(2026, 12, 1, 12)
        barrier = threading.Barrier(2)

        def claim() -> int | None:
            with self.session_factory() as db:
                barrier.wait(timeout=5)
                notification = RentalInterestNotificationRepository(
                    db,
                ).get_next_pending_whatsapp(now)
                claimed_id = (
                    notification.notification_id
                    if notification is not None
                    else None
                )
                db.commit()
                return claimed_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed_ids = list(pool.map(lambda _index: claim(), range(2)))

        self.assertEqual(claimed_ids.count(1), 1)
        self.assertEqual(claimed_ids.count(None), 1)
        with Session(self.engine) as db:
            row = db.get(RentalInterestNotification, 1)
            self.assertEqual(row.whatsapp_delivery_status, "sending")
            self.assertEqual(row.status, "processing")


class NotificationWorkerLifecycleTests(unittest.TestCase):
    def test_worker_stops_cleanly_when_stop_event_is_set(self) -> None:
        stop_event = threading.Event()
        worker = NotificationWorker(
            session_factory=None,
            worker_id="test-worker",
            poll_interval_seconds=0.01,
        )
        heartbeat_states: list[str] = []
        worker._write_heartbeat = lambda state, **_kwargs: heartbeat_states.append(
            state,
        )

        def run_idle_pass() -> bool:
            stop_event.set()
            return False

        worker.run_once = run_idle_pass
        worker.run(stop_event)

        self.assertEqual(
            heartbeat_states,
            ["running", "running", "stopped"],
        )

    def test_heartbeat_constraints_and_metrics_persist(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        NotificationWorkerHeartbeat.__table__.create(engine)
        with Session(engine) as db:
            heartbeat = NotificationWorkerHeartbeat(
                worker_id="worker-1",
                status="running",
                started_at=datetime(2026, 12, 1, 10),
                heartbeat_at=datetime(2026, 12, 1, 10),
                processed_events=4,
                notifications_sent=3,
                notifications_failed=1,
                notifications_recovered=2,
            )
            db.add(heartbeat)
            db.commit()
            stored = db.scalar(
                select(NotificationWorkerHeartbeat).where(
                    NotificationWorkerHeartbeat.worker_id == "worker-1",
                ),
            )
            self.assertEqual(stored.notifications_sent, 3)
            self.assertEqual(stored.notifications_recovered, 2)
        engine.dispose()
