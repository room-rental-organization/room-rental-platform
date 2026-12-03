import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from tempfile import TemporaryDirectory
from threading import Barrier

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import URL

from app.db.base import Base
from app.models.area import Area
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy
from app.repositories.lead_repository import LeadRepository
from app.schemas.vacancy import VacancyCompletionRequest, VacancyCreateRequest
from app.services.vacancy_service import (
    VacancyConflictError,
    VacancyForbiddenError,
    VacancyConflictError,
    VacancyStateError,
    VacancyValidationError,
    VacancyService,
)


class VacancyCompletionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = TemporaryDirectory()
        self.engine = create_engine(
            URL.create(
                "sqlite+pysqlite",
                database=f"{self.temp_directory.name}\\completion.db",
            ),
            connect_args={"timeout": 10},
        )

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
                for user_id in (7, 8, 9, 10)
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
                UserRole(user_id=9, role_id=2),
                UserRole(user_id=10, role_id=2),
            ],
        )
        self.db.add(Area(area_id=12, name="Central"))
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
                date_available=date(2026, 11, 1),
                availability_status="available",
                status="active",
            ),
        )
        self.db.flush()
        self.db.add(
            Vacancy(
                vacancy_id=21,
                listing_id=14,
                availability_date=date(2026, 12, 1),
                monthly_rent=Decimal("4500.00"),
                status="open",
                created_at=datetime(2026, 10, 1),
                updated_at=datetime(2026, 10, 1),
            ),
        )
        self.db.flush()
        self.db.add_all(
            [
                ContactRequest(
                    request_id=5,
                    listing_id=14,
                    vacancy_id=21,
                    tenant_id=7,
                    status="approved",
                    requested_at=datetime(2026, 10, 2),
                ),
                ContactRequest(
                    request_id=6,
                    listing_id=14,
                    vacancy_id=21,
                    tenant_id=9,
                    status="pending",
                    requested_at=datetime(2026, 10, 3),
                ),
                ContactRequest(
                    request_id=7,
                    listing_id=14,
                    tenant_id=10,
                    status="pending",
                    requested_at=datetime(2026, 10, 4),
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                ContactRequestHistory(
                    request_id=request_id,
                    from_status=None,
                    to_status="pending",
                    actor_user_id=tenant_id,
                    changed_at=datetime(2026, 10, 2),
                )
                for request_id, tenant_id in ((5, 7), (6, 9), (7, 10))
            ],
        )
        self.db.add(
            ContactRequestHistory(
                request_id=5,
                from_status="pending",
                to_status="approved",
                actor_user_id=8,
                changed_at=datetime(2026, 10, 5),
            ),
        )
        self.leads = LeadRepository(self.db)
        self.selected_lead = self.leads.ensure_for_contact_request(
            contact_request_id=5,
            tenant_id=7,
            landlord_id=8,
            listing_id=14,
            created_at=datetime(2026, 10, 2),
            vacancy_id=21,
        )
        self.other_lead = self.leads.ensure_for_contact_request(
            contact_request_id=6,
            tenant_id=9,
            landlord_id=8,
            listing_id=14,
            created_at=datetime(2026, 10, 3),
            vacancy_id=21,
        )
        self.selected_lead.stage = "INTERESTED"
        self.db.add(
            LeadStageHistory(
                lead_id=self.selected_lead.lead_id,
                from_stage="NEW",
                to_stage="INTERESTED",
                actor_user_id=8,
                changed_at=datetime(2026, 10, 5),
            ),
        )
        self.db.commit()
        self.service = VacancyService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()
        self.temp_directory.cleanup()

    def completion_request(self, **overrides) -> VacancyCompletionRequest:
        payload = {
            "tenant_id": 7,
            "move_in_date": date(2026, 12, 5),
            "lead_id": self.selected_lead.lead_id,
        }
        payload.update(overrides)
        return VacancyCompletionRequest(**payload)

    def test_completion_closes_linked_enquiries_and_preserves_history(self) -> None:
        result = self.service.complete(
            21,
            8,
            self.completion_request(),
        )

        self.db.expire_all()
        self.assertEqual(result.vacancy.status, "filled")
        self.assertEqual(result.occupancy.tenant_id, 7)
        self.assertEqual(result.closed_enquiry_count, 2)
        self.assertEqual(result.unsuccessful_lead_count, 1)
        self.assertEqual(result.unlinked_enquiry_count, 1)
        self.assertEqual(self.db.get(Listing, 14).availability_status, "occupied")
        self.assertEqual(self.db.get(ContactRequest, 5).status, "closed")
        self.assertEqual(self.db.get(ContactRequest, 6).status, "closed")
        self.assertIsNotNone(self.db.get(ContactRequest, 5).closure_reason)
        self.assertEqual(self.db.get(ContactRequest, 7).status, "pending")
        self.assertIsNone(self.db.get(ContactRequest, 7).vacancy_id)
        self.assertEqual(self.db.get(Lead, self.selected_lead.lead_id).stage, "RENTED")
        self.assertEqual(self.db.get(Lead, self.other_lead.lead_id).stage, "UNSUCCESSFUL")
        self.assertEqual(
            self.db.scalar(
                select(func.count(ContactRequestHistory.history_id)).where(
                    ContactRequestHistory.request_id == 5,
                ),
            ),
            3,
        )
        self.assertEqual(
            self.db.scalar(
                select(func.count(LeadStageHistory.history_id)).where(
                    LeadStageHistory.lead_id == self.selected_lead.lead_id,
                ),
            ),
            3,
        )

    def test_duplicate_completion_does_not_create_another_occupancy(self) -> None:
        self.service.complete(21, 8, self.completion_request())

        with self.assertRaises(VacancyStateError):
            self.service.complete(21, 8, self.completion_request())

        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            1,
        )

    def test_cancelled_vacancy_cannot_be_filled(self) -> None:
        vacancy = self.db.get(Vacancy, 21)
        vacancy.status = "cancelled"
        vacancy.completed_at = datetime(2026, 11, 1)
        self.db.commit()

        with self.assertRaises(VacancyStateError):
            self.service.complete(21, 8, self.completion_request())

        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            0,
        )

    def test_explicit_legacy_lead_selection_links_enquiry_during_completion(
        self,
    ) -> None:
        self.selected_lead.vacancy_id = None
        self.db.get(ContactRequest, 5).vacancy_id = None
        self.db.commit()

        result = self.service.complete(
            21,
            8,
            self.completion_request(),
        )

        self.db.expire_all()
        self.assertEqual(self.db.get(Lead, self.selected_lead.lead_id).vacancy_id, 21)
        self.assertEqual(self.db.get(ContactRequest, 5).vacancy_id, 21)
        self.assertEqual(result.unlinked_enquiry_count, 1)

    def test_rejects_move_in_before_availability_without_writes(self) -> None:
        with self.assertRaises(VacancyValidationError):
            self.service.complete(
                21,
                8,
                self.completion_request(move_in_date=date(2026, 11, 30)),
            )

        self.assertEqual(self.db.get(Vacancy, 21).status, "open")
        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            0,
        )

    def test_rejects_tenant_not_associated_with_the_lead(self) -> None:
        with self.assertRaises(VacancyValidationError):
            self.service.complete(
                21,
                8,
                self.completion_request(tenant_id=9),
            )

        self.assertEqual(self.db.get(Vacancy, 21).status, "open")

    def test_rejects_nonexistent_tenant_without_writes(self) -> None:
        with self.assertRaises(VacancyValidationError):
            self.service.complete(
                21,
                8,
                self.completion_request(tenant_id=999),
            )

        self.assertEqual(self.db.get(Vacancy, 21).status, "open")
        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            0,
        )

    def test_rejects_non_owner_without_writes(self) -> None:
        with self.assertRaises(VacancyForbiddenError):
            self.service.complete(21, 9, self.completion_request())

        self.assertEqual(self.db.get(Vacancy, 21).status, "open")

    def test_commit_failure_rolls_back_occupancy_and_all_state_changes(self) -> None:
        def fail_commit(_session) -> None:
            raise SQLAlchemyError("injected commit failure")

        event.listen(self.db, "before_commit", fail_commit)
        with self.assertRaises(SQLAlchemyError):
            self.service.complete(21, 8, self.completion_request())
        event.remove(self.db, "before_commit", fail_commit)

        self.db.expire_all()
        self.assertEqual(self.db.get(Vacancy, 21).status, "open")
        self.assertEqual(self.db.get(ContactRequest, 6).status, "pending")
        self.assertEqual(self.db.get(Lead, self.other_lead.lead_id).stage, "NEW")
        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            0,
        )

    def test_database_rejects_second_occupancy_for_vacancy(self) -> None:
        self.service.complete(21, 8, self.completion_request())
        self.db.add(
            Occupancy(
                vacancy_id=21,
                listing_id=14,
                tenant_id=9,
                move_in_date=date(2026, 12, 5),
                monthly_rent=Decimal("4500.00"),
            ),
        )

        with self.assertRaises(SQLAlchemyError):
            self.db.commit()

        self.db.rollback()
        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            1,
        )

    def test_database_rejects_mismatched_vacancy_and_room(self) -> None:
        self.db.add(
            Occupancy(
                vacancy_id=21,
                listing_id=999,
                tenant_id=9,
                move_in_date=date(2026, 12, 5),
                monthly_rent=Decimal("4500.00"),
            ),
        )

        with self.assertRaises(SQLAlchemyError):
            self.db.commit()

        self.db.rollback()

    def test_concurrent_completion_attempts_create_only_one_occupancy(self) -> None:
        barrier = Barrier(2)

        def complete_concurrently() -> str:
            session = self.session_factory()
            service = VacancyService(session)
            get_by_id = service._vacancies.get_by_id

            def read_locked_vacancy(vacancy_id, *, for_update=False):
                vacancy = get_by_id(vacancy_id, for_update=for_update)
                if for_update and vacancy is not None:
                    barrier.wait(timeout=5)
                return vacancy

            service._vacancies.get_by_id = read_locked_vacancy
            try:
                service.complete(21, 8, self.completion_request())
                return "completed"
            except (
                VacancyConflictError,
                VacancyStateError,
                SQLAlchemyError,
            ) as exc:
                return type(exc).__name__
            finally:
                session.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _index: complete_concurrently(), range(2)))

        self.db.expire_all()
        self.assertEqual(outcomes.count("completed"), 1)
        self.assertEqual(
            self.db.scalar(select(func.count(Occupancy.occupancy_id))),
            1,
        )
        self.assertEqual(self.db.get(Vacancy, 21).status, "filled")

    def test_room_can_open_a_new_vacancy_after_previous_vacancy_is_filled(
        self,
    ) -> None:
        self.service.complete(21, 8, self.completion_request())
        next_vacancy = self.service.create(
            14,
            8,
            VacancyCreateRequest(
                availability_date=date(2027, 1, 1),
                monthly_rent=Decimal("4700.00"),
            ),
            today=date(2026, 12, 1),
        )
        opened_vacancy = self.service.open(
            next_vacancy.vacancy_id,
            8,
            today=date(2026, 12, 1),
        )

        self.db.expire_all()
        self.assertEqual(opened_vacancy.status, "open")
        self.assertEqual(self.db.get(Listing, 14).availability_status, "available")
        self.assertEqual(
            self.db.scalar(
                select(func.count(Vacancy.vacancy_id)).where(
                    Vacancy.listing_id == 14,
                ),
            ),
            2,
        )


if __name__ == "__main__":
    unittest.main()
