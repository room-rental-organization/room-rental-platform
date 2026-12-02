import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from app.models.listing import Listing
from app.models.vacancy import Vacancy
from app.schemas.vacancy import (
    VacancyCreateRequest,
    VacancyUpdateRequest,
)
from app.services.vacancy_service import (
    VacancyConflictError,
    VacancyForbiddenError,
    VacancyNotFoundError,
    VacancyStateError,
    VacancyValidationError,
    VacancyService,
)


class VacancyServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        monitor_patch.start()
        self.addCleanup(monitor_patch.stop)
        self.listings = Mock()
        self.vacancies = Mock()
        self.service = VacancyService(self.db)
        self.service._listings = self.listings
        self.service._vacancies = self.vacancies
        actor_role_patch = patch(
            "app.services.vacancy_service.actor_role_for_user",
            return_value="landlord",
        )
        actor_role_patch.start()
        self.addCleanup(actor_role_patch.stop)

    @staticmethod
    def make_listing() -> Listing:
        return Listing(
            listing_id=12,
            landlord_id=8,
            area_id=3,
            title="Room",
            description="A room",
            room_type="single_room",
            monthly_rent=Decimal("4200"),
            deposit_amount=Decimal("4200"),
            address="Test address",
            date_available=date(2026, 12, 1),
            status="active",
            availability_status="available",
        )

    @staticmethod
    def make_vacancy(
        status: str = "upcoming",
        vacancy_id: int = 21,
    ) -> Vacancy:
        return Vacancy(
            vacancy_id=vacancy_id,
            listing_id=12,
            availability_date=date(2026, 12, 15),
            monthly_rent=Decimal("4500.00"),
            status=status,
            created_at=datetime(2026, 12, 1),
            updated_at=datetime(2026, 12, 1),
        )

    def test_create_assigns_listing_and_starts_upcoming(self) -> None:
        listing = self.make_listing()
        self.listings.get_by_id.return_value = listing
        self.vacancies.get_active_for_listing.return_value = None

        def add(vacancy: Vacancy) -> Vacancy:
            vacancy.vacancy_id = 21
            vacancy.created_at = datetime(2026, 12, 1)
            vacancy.updated_at = datetime(2026, 12, 1)
            return vacancy

        self.vacancies.add.side_effect = add
        result = self.service.create(
            12,
            8,
            VacancyCreateRequest(
                availability_date=date(2026, 12, 15),
                monthly_rent=Decimal("4500.00"),
            ),
            today=date(2026, 12, 1),
        )

        self.assertEqual(result.status, "upcoming")
        self.assertEqual(result.listing_id, 12)
        self.db.commit.assert_called_once()

    def test_create_rejects_missing_room(self) -> None:
        self.listings.get_by_id.return_value = None

        with self.assertRaises(VacancyNotFoundError):
            self.service.create(
                12,
                8,
                VacancyCreateRequest(
                    availability_date=date(2026, 12, 15),
                    monthly_rent=Decimal("4500"),
                ),
            )

    def test_create_rejects_room_not_owned_by_landlord(self) -> None:
        listing = self.make_listing()
        listing.landlord_id = 99
        self.listings.get_by_id.return_value = listing

        with self.assertRaises(VacancyForbiddenError):
            self.service.create(
                12,
                8,
                VacancyCreateRequest(
                    availability_date=date(2026, 12, 15),
                    monthly_rent=Decimal("4500"),
                ),
            )

    def test_create_allows_administrator(self) -> None:
        listing = self.make_listing()
        self.listings.get_by_id.return_value = listing
        self.vacancies.get_active_for_listing.return_value = None

        def add(vacancy: Vacancy) -> Vacancy:
            vacancy.vacancy_id = 21
            vacancy.created_at = datetime(2026, 12, 1)
            vacancy.updated_at = datetime(2026, 12, 1)
            return vacancy

        self.vacancies.add.side_effect = add

        with patch(
            "app.services.vacancy_service.actor_role_for_user",
            return_value="admin",
        ):
            result = self.service.create(
                12,
                1,
                VacancyCreateRequest(
                    availability_date=date(2026, 12, 15),
                    monthly_rent=Decimal("4500"),
                ),
                is_admin=True,
                today=date(2026, 12, 1),
            )

        self.assertEqual(result.status, "upcoming")

    def test_create_rejects_duplicate_active_vacancy(self) -> None:
        self.listings.get_by_id.return_value = self.make_listing()
        self.vacancies.get_active_for_listing.return_value = self.make_vacancy(
            "open",
        )

        with self.assertRaises(VacancyConflictError):
            self.service.create(
                12,
                8,
                VacancyCreateRequest(
                    availability_date=date(2026, 12, 15),
                    monthly_rent=Decimal("4500"),
                ),
                today=date(2026, 12, 1),
            )

    def test_create_rejects_past_availability_date(self) -> None:
        self.listings.get_by_id.return_value = self.make_listing()
        self.vacancies.get_active_for_listing.return_value = None

        with self.assertRaises(VacancyValidationError):
            self.service.create(
                12,
                8,
                VacancyCreateRequest(
                    availability_date=date(2026, 11, 1),
                    monthly_rent=Decimal("4500"),
                ),
                today=date(2026, 12, 1),
            )

    def test_open_pause_resume_cancel_transition(self) -> None:
        vacancy = self.make_vacancy("upcoming")
        self.vacancies.get_by_id.return_value = vacancy
        listing = self.make_listing()
        self.listings.get_by_id.return_value = listing

        opened = self.service.open(
            21,
            8,
            today=date(2026, 12, 1),
        )
        paused = self.service.pause(21, 8)
        resumed = self.service.resume(
            21,
            8,
            today=date(2026, 12, 1),
        )
        cancelled = self.service.cancel(21, 8)

        self.assertEqual(opened.status, "open")
        self.assertEqual(paused.status, "paused")
        self.assertEqual(resumed.status, "open")
        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNotNone(cancelled.completed_at)
        self.assertEqual(listing.availability_status, "available")

    def test_open_restores_a_previously_occupied_room_to_available(self) -> None:
        vacancy = self.make_vacancy("upcoming")
        listing = self.make_listing()
        listing.availability_status = "occupied"
        self.vacancies.get_by_id.return_value = vacancy
        self.listings.get_by_id.return_value = listing

        self.service.open(21, 8, today=date(2026, 12, 1))

        self.assertEqual(listing.availability_status, "available")

    def test_filled_vacancy_cannot_be_reopened_or_updated(self) -> None:
        vacancy = self.make_vacancy("filled")
        vacancy.completed_at = datetime(2026, 12, 10)
        self.vacancies.get_by_id.return_value = vacancy
        self.listings.get_by_id.return_value = self.make_listing()

        with self.assertRaises(VacancyStateError):
            self.service.open(
                21,
                8,
                today=date(2026, 12, 1),
            )
        with self.assertRaises(VacancyStateError):
            self.service.update(
                21,
                8,
                VacancyUpdateRequest(monthly_rent=Decimal("4600")),
            )

    def test_owner_access_is_enforced_for_individual_vacancy(self) -> None:
        vacancy = self.make_vacancy()
        vacancy.listing_id = 12
        listing = self.make_listing()
        listing.landlord_id = 99
        self.vacancies.get_by_id.return_value = vacancy
        self.listings.get_by_id.return_value = listing

        with self.assertRaises(VacancyForbiddenError):
            self.service.get(21, 8)


if __name__ == "__main__":
    unittest.main()
