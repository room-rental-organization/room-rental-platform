import unittest
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.area import Area
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.models.listing import Listing
from app.models.rental_interest import RentalInterest
from app.models.vacancy import Vacancy, VacancyLifecycleEvent
from app.schemas.vacancy import (
    VacancyCompletionRequest,
    VacancyCreateRequest,
    VacancyUpdateRequest,
)
from app.services.vacancy_service import (
    VacancyForbiddenError,
    VacancyService,
    VacancyStateError,
)


class VacancyEventHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        self.db = self.session_factory()
        self.db.add_all(
            [
                User(
                    user_id=user_id,
                    full_name=f"User {user_id}",
                    phone_no=f"+2782000000{user_id}",
                    email=f"user{user_id}@example.test",
                )
                for user_id in (7, 8, 9)
            ],
        )
        self.db.add_all(
            [
                Role(role_id=1, name="landlord"),
                Role(role_id=2, name="tenant"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                UserRole(user_id=8, role_id=1),
                UserRole(user_id=7, role_id=2),
                Area(area_id=12, name="Central"),
            ],
        )
        self.db.flush()
        self.db.add(
            Listing(
                listing_id=14,
                landlord_id=8,
                area_id=12,
                title="Room",
                description="Room available",
                room_type="single_room",
                monthly_rent=Decimal("2500.00"),
                deposit_amount=Decimal("2500.00"),
                address="1 Main Road",
                date_available=date.today(),
                availability_status="available",
                status="active",
            ),
        )
        self.db.commit()
        self.service = VacancyService(self.db)
        self.today = date.today()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def create_vacancy(
        self,
        *,
        expires_at: datetime | None = None,
    ) -> int:
        vacancy = self.service.create(
            14,
            8,
            VacancyCreateRequest(
                availability_date=self.today,
                monthly_rent=Decimal("4500.00"),
                expires_at=expires_at,
            ),
            today=self.today,
        )
        return vacancy.vacancy_id

    def test_records_lifecycle_statuses_actor_and_chronological_order(self) -> None:
        vacancy_id = self.create_vacancy()
        self.service.open(vacancy_id, 8, today=self.today)
        self.service.pause(vacancy_id, 8)
        self.service.resume(vacancy_id, 8, today=self.today)
        self.service.update(
            vacancy_id,
            8,
            VacancyUpdateRequest(monthly_rent=Decimal("4600.00")),
        )
        self.service.complete(
            vacancy_id,
            8,
            VacancyCompletionRequest(
                tenant_id=7,
                move_in_date=self.today,
            ),
        )

        events = self.service.event_history(vacancy_id, 8)

        self.assertEqual(
            [item.event_type for item in events],
            ["created", "opened", "paused", "resumed", "updated", "filled"],
        )
        self.assertEqual(
            [(item.previous_status, item.new_status) for item in events],
            [
                (None, "upcoming"),
                ("upcoming", "open"),
                ("open", "paused"),
                ("paused", "open"),
                ("open", "open"),
                ("open", "filled"),
            ],
        )
        self.assertTrue(
            all(item.actor_user_id == 8 for item in events),
        )
        self.assertTrue(all(item.actor_name == "User 8" for item in events))
        self.assertEqual(
            events[4].event_metadata,
            {"changed_fields": ["monthly_rent"]},
        )
        self.assertEqual(
            list(events),
            sorted(events, key=lambda item: (item.occurred_at, item.event_id)),
        )

    def test_cancelled_and_system_expired_events_are_recorded(self) -> None:
        cancelled_id = self.create_vacancy()
        self.service.cancel(cancelled_id, 8)

        expiry_time = datetime.combine(self.today, time.min)
        expired_id = self.create_vacancy(expires_at=expiry_time)
        expiry_processed_at = max(
            expiry_time + timedelta(seconds=1),
            self.db.get(Vacancy, expired_id).created_at
            + timedelta(seconds=1),
        )
        self.assertEqual(
            self.service.expire_due_vacancies(now=expiry_processed_at),
            1,
        )

        cancelled_event = self.service.event_history(cancelled_id, 8)[-1]
        expired_event = self.service.event_history(expired_id, 8)[-1]

        self.assertEqual(
            (cancelled_event.event_type, cancelled_event.previous_status,
             cancelled_event.new_status),
            ("cancelled", "upcoming", "cancelled"),
        )
        self.assertEqual(cancelled_event.actor_user_id, 8)
        self.assertEqual(
            (expired_event.event_type, expired_event.previous_status,
             expired_event.new_status),
            ("expired", "upcoming", "expired"),
        )
        self.assertEqual(expired_event.actor_type, "system")
        self.assertIsNone(expired_event.actor_user_id)
        self.assertEqual(
            self.service.expire_due_vacancies(
                now=expiry_processed_at + timedelta(days=1),
            ),
            0,
        )
        self.assertEqual(
            self.db.scalar(
                select(func.count(VacancyLifecycleEvent.event_id)).where(
                    VacancyLifecycleEvent.vacancy_id == expired_id,
                ),
            ),
            2,
        )

    def test_no_op_update_and_repeated_transition_do_not_add_events(self) -> None:
        vacancy_id = self.create_vacancy()
        self.service.open(vacancy_id, 8, today=self.today)
        self.service.update(
            vacancy_id,
            8,
            VacancyUpdateRequest(monthly_rent=Decimal("4500.00")),
        )

        with self.assertRaises(VacancyStateError):
            self.service.open(vacancy_id, 8, today=self.today)

        self.assertEqual(
            self.db.scalar(
                select(func.count(VacancyLifecycleEvent.event_id)).where(
                    VacancyLifecycleEvent.vacancy_id == vacancy_id,
                ),
            ),
            2,
        )

    def test_event_failure_rolls_back_the_lifecycle_transition(self) -> None:
        vacancy_id = self.create_vacancy()
        self.service.open(vacancy_id, 8, today=self.today)
        event_count = self.db.scalar(
            select(func.count(VacancyLifecycleEvent.event_id)).where(
                VacancyLifecycleEvent.vacancy_id == vacancy_id,
            ),
        )

        def fail_event_flush(session, _flush_context, _instances) -> None:
            if any(
                isinstance(item, VacancyLifecycleEvent)
                and item.event_type == "paused"
                for item in session.new
            ):
                raise SQLAlchemyError("injected event write failure")

        event.listen(self.db, "before_flush", fail_event_flush)
        try:
            with self.assertRaises(SQLAlchemyError):
                self.service.pause(vacancy_id, 8)
        finally:
            event.remove(self.db, "before_flush", fail_event_flush)

        self.db.expire_all()
        self.assertEqual(self.db.get(Vacancy, vacancy_id).status, "open")
        self.assertEqual(
            self.db.scalar(
                select(func.count(VacancyLifecycleEvent.event_id)).where(
                    VacancyLifecycleEvent.vacancy_id == vacancy_id,
                ),
            ),
            event_count,
        )

    def test_event_history_is_owner_scoped_and_preserves_rows(self) -> None:
        vacancy_id = self.create_vacancy()
        event_id = self.service.event_history(vacancy_id, 8)[0].event_id

        with self.assertRaises(VacancyForbiddenError):
            self.service.event_history(vacancy_id, 7)

        self.assertIsNotNone(self.db.get(VacancyLifecycleEvent, event_id))


if __name__ == "__main__":
    unittest.main()
