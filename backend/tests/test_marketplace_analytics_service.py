import unittest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.area import Area
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.services.marketplace_analytics_service import (
    MarketplaceAnalyticsRangeError,
    MarketplaceAnalyticsService,
)


class MarketplaceAnalyticsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        tables = [
            User.__table__,
            Role.__table__,
            UserRole.__table__,
            Area.__table__,
            Listing.__table__,
            Vacancy.__table__,
            Occupancy.__table__,
            VacancyLifecycleEvent.__table__,
            VacancyMatchExposure.__table__,
            ContactRequest.__table__,
            ContactRequestHistory.__table__,
            Lead.__table__,
            LeadStageHistory.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=tables)
        self.db = Session(self.engine, expire_on_commit=False)
        self._seed_records()
        self.service = MarketplaceAnalyticsService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def _seed_records(self) -> None:
        self.db.add_all(
            [
                User(
                    user_id=1,
                    full_name="Landlord",
                    phone_no="+27100000001",
                    email="landlord@example.test",
                    created_at=datetime(2025, 12, 1),
                ),
                User(
                    user_id=2,
                    full_name="Tenant One",
                    phone_no="+27100000002",
                    email="tenant-one@example.test",
                    created_at=datetime(2025, 12, 2),
                ),
                User(
                    user_id=3,
                    full_name="Tenant Two",
                    phone_no="+27100000003",
                    email="tenant-two@example.test",
                    created_at=datetime(2025, 12, 3),
                ),
                Role(role_id=1, name="landlord"),
                Role(role_id=2, name="tenant"),
                Area(area_id=1, name="Central"),
                UserRole(user_id=1, role_id=1),
                UserRole(user_id=2, role_id=2),
                UserRole(user_id=3, role_id=2),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                Listing(
                    listing_id=10,
                    landlord_id=1,
                    area_id=1,
                    title="Room",
                    description="Room details",
                    room_type="single_room",
                    monthly_rent=Decimal("4000.00"),
                    deposit_amount=Decimal("4000.00"),
                    address="1 Main Road",
                    date_available=date(2026, 1, 1),
                    status="active",
                    created_at=datetime(2025, 12, 5),
                    updated_at=datetime(2025, 12, 5),
                ),
                Listing(
                    listing_id=11,
                    landlord_id=1,
                    area_id=1,
                    title="Another room",
                    description="Another room description",
                    room_type="single_room",
                    monthly_rent=Decimal("4100.00"),
                    deposit_amount=Decimal("4100.00"),
                    address="2 Main Road",
                    date_available=date(2026, 2, 1),
                    status="active",
                    created_at=datetime(2025, 12, 6),
                    updated_at=datetime(2025, 12, 6),
                ),
            ],
        )
        self.db.add_all(
            [
                Vacancy(
                    vacancy_id=101,
                    listing_id=10,
                    availability_date=date(2026, 1, 1),
                    monthly_rent=Decimal("4000.00"),
                    status="filled",
                    created_at=datetime(2026, 1, 1),
                    updated_at=datetime(2026, 1, 10),
                    completed_at=datetime(2026, 1, 10),
                ),
                Vacancy(
                    vacancy_id=102,
                    listing_id=10,
                    availability_date=date(2026, 1, 31),
                    monthly_rent=Decimal("4000.00"),
                    status="open",
                    created_at=datetime(2026, 1, 20),
                    updated_at=datetime(2026, 1, 31),
                ),
                Vacancy(
                    vacancy_id=103,
                    listing_id=10,
                    availability_date=date(2026, 1, 15),
                    monthly_rent=Decimal("4000.00"),
                    status="filled",
                    created_at=datetime(2026, 1, 1),
                    updated_at=datetime(2026, 1, 15),
                    completed_at=datetime(2026, 1, 15),
                ),
                Vacancy(
                    vacancy_id=104,
                    listing_id=11,
                    availability_date=date(2026, 2, 1),
                    monthly_rent=Decimal("4000.00"),
                    status="upcoming",
                    created_at=datetime(2026, 1, 20),
                    updated_at=datetime(2026, 1, 20),
                ),
            ],
        )
        self.db.flush()
        self.db.add(
            Occupancy(
                occupancy_id=601,
                vacancy_id=101,
                listing_id=10,
                tenant_id=2,
                move_in_date=date(2026, 1, 10),
                monthly_rent=Decimal("4000.00"),
                created_at=datetime(2026, 1, 10),
                updated_at=datetime(2026, 1, 10),
            ),
        )
        self.db.flush()
        self.db.add(
            VacancyMatchExposure(
                exposure_id=801,
                tenant_id=3,
                vacancy_id=102,
                exposure_date=date(2026, 1, 3),
                exposed_at=datetime(2026, 1, 3, 11),
            ),
        )
        self.db.flush()
        self.db.add_all(
            [
                self._vacancy_event(
                    1, 101, "opened", "upcoming", "open",
                    datetime(2026, 1, 1, 0, 0),
                ),
                self._vacancy_event(
                    2, 101, "resumed", "paused", "open",
                    datetime(2026, 1, 5),
                ),
                self._vacancy_event(
                    3, 101, "filled", "open", "filled",
                    datetime(2026, 1, 10, 0, 0),
                ),
                self._vacancy_event(
                    4, 102, "opened", "upcoming", "open",
                    datetime(2026, 1, 31, 23, 59),
                ),
                self._vacancy_event(
                    5, 103, "filled", "open", "filled",
                    datetime(2026, 1, 15),
                ),
                self._vacancy_event(
                    6, 104, "opened", "upcoming", "open",
                    datetime(2026, 2, 1),
                ),
                ContactRequest(
                    request_id=501,
                    listing_id=10,
                    vacancy_id=101,
                    tenant_id=2,
                    status="approved",
                    requested_at=datetime(2026, 1, 2, 9),
                ),
                ContactRequest(
                    request_id=502,
                    listing_id=10,
                    vacancy_id=102,
                    tenant_id=3,
                    status="pending",
                    requested_at=datetime(2026, 1, 31, 23, 59),
                    match_exposure_id=801,
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                ContactRequestHistory(
                    history_id=1,
                    request_id=501,
                    from_status=None,
                    to_status="pending",
                    actor_user_id=2,
                    changed_at=datetime(2026, 1, 2, 9),
                ),
                ContactRequestHistory(
                    history_id=2,
                    request_id=501,
                    from_status="pending",
                    to_status="approved",
                    actor_user_id=1,
                    changed_at=datetime(2026, 1, 2, 12),
                ),
                Lead(
                    lead_id=701,
                    contact_request_id=501,
                    tenant_id=2,
                    landlord_id=1,
                    listing_id=10,
                    vacancy_id=101,
                    stage="RENTED",
                    created_at=datetime(2026, 1, 2, 9),
                    updated_at=datetime(2026, 1, 9),
                    rented_at=datetime(2026, 1, 9),
                ),
                Lead(
                    lead_id=702,
                    contact_request_id=502,
                    tenant_id=3,
                    landlord_id=1,
                    listing_id=10,
                    vacancy_id=102,
                    stage="NEW",
                    created_at=datetime(2026, 1, 31, 23, 59),
                    updated_at=datetime(2026, 1, 31, 23, 59),
                ),
                LeadStageHistory(
                    history_id=1,
                    lead_id=701,
                    from_stage="VIEWING_SCHEDULED",
                    to_stage="VIEWING_COMPLETED",
                    actor_user_id=1,
                    changed_at=datetime(2026, 1, 4, 10),
                ),
                LeadStageHistory(
                    history_id=2,
                    lead_id=701,
                    from_stage="INTERESTED",
                    to_stage="RENTED",
                    actor_user_id=1,
                    changed_at=datetime(2026, 1, 9, 10),
                ),
            ],
        )
        self.db.commit()

    @staticmethod
    def _vacancy_event(
        event_id: int,
        vacancy_id: int,
        event_type: str,
        previous_status: str,
        new_status: str,
        occurred_at: datetime,
    ) -> VacancyLifecycleEvent:
        return VacancyLifecycleEvent(
            event_id=event_id,
            vacancy_id=vacancy_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_type="user",
            actor_user_id=1,
            occurred_at=occurred_at,
        )

    def test_daily_report_uses_inclusive_dates_and_first_lifecycle_events(self):
        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "daily",
            now=datetime(2026, 1, 31, 23, 59),
        )

        self.assertEqual(report.reporting_period.end_at_exclusive, datetime(2026, 2, 1))
        self.assertEqual(report.inventory.registered_tenants, 2)
        self.assertEqual(report.inventory.registered_landlords, 1)
        self.assertEqual(report.inventory.total_rooms, 2)
        self.assertIsNone(report.inventory.total_properties)
        self.assertEqual(report.inventory.active_vacancies, 1)
        self.assertEqual(report.inventory.filled_vacancies, 2)
        self.assertEqual(report.inventory.total_enquiries, 2)
        self.assertEqual(report.inventory.active_enquiries, 2)
        self.assertEqual(report.metrics.vacancies_opened, 2)
        self.assertEqual(report.metrics.vacancies_filled, 2)
        self.assertEqual(report.metrics.vacancy_fill_rate_numerator, 1)
        self.assertEqual(report.metrics.vacancy_fill_rate_denominator, 2)
        self.assertEqual(report.metrics.vacancy_fill_rate, 0.5)
        self.assertAlmostEqual(report.metrics.average_time_to_fill_days, 9.0)
        self.assertEqual(report.metrics.enquiries, 2)
        self.assertEqual(report.metrics.completed_viewings, 1)
        self.assertEqual(report.metrics.vacancy_enquiry_conversion_rate, 0.5)
        self.assertEqual(
            report.metrics.tenant_to_vacancy_match_conversion_rate,
            1.0,
        )
        self.assertAlmostEqual(
            report.metrics.average_landlord_response_hours,
            3.0,
        )
        self.assertEqual(report.data_quality.fills_without_prior_open_event, 1)
        self.assertEqual(report.data_quality.filled_events_without_occupancy, 1)
        self.assertEqual(report.data_quality.enquiries_without_lead_history, 1)
        self.assertEqual(
            report.data_quality.enquiries_without_landlord_response_record,
            1,
        )
        self.assertEqual(
            report.buckets[0].vacancies_opened,
            1,
        )
        self.assertEqual(
            report.buckets[-1].enquiries,
            1,
        )
        self.assertEqual(
            report.metric_definitions["total_properties"],
            "Unavailable because the schema has no canonical property identifier.",
        )

    def test_weekly_and_monthly_bucket_starts_follow_calendar_boundaries(self):
        weekly = self.service.report(
            date(2026, 1, 31),
            date(2026, 1, 31),
            "weekly",
        )
        monthly = self.service.report(
            date(2026, 1, 31),
            date(2026, 1, 31),
            "monthly",
        )

        self.assertEqual(weekly.buckets[0].bucket_start, date(2026, 1, 26))
        self.assertEqual(weekly.buckets[0].vacancies_opened, 1)
        self.assertEqual(monthly.buckets[0].bucket_start, date(2026, 1, 1))
        self.assertEqual(monthly.buckets[0].vacancies_opened, 1)

    def test_registration_buckets_use_inclusive_start_and_exclusive_end(self):
        self.db.add_all(
            [
                User(
                    user_id=4,
                    full_name="Start-boundary tenant",
                    phone_no="+27100000004",
                    email="start-boundary@example.test",
                    created_at=datetime(2026, 1, 1),
                ),
                User(
                    user_id=5,
                    full_name="End-boundary tenant",
                    phone_no="+27100000005",
                    email="end-boundary@example.test",
                    created_at=datetime(2026, 2, 1),
                ),
                UserRole(user_id=4, role_id=2),
                UserRole(user_id=5, role_id=2),
            ],
        )
        self.db.commit()

        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "daily",
        )

        self.assertEqual(report.buckets[0].tenant_registrations, 1)
        self.assertEqual(
            sum(bucket.tenant_registrations for bucket in report.buckets),
            1,
        )

    def test_match_exposure_is_deduplicated_per_tenant_vacancy_and_day(self):
        exposures = self.service.record_match_exposures(
            3,
            [102],
            now=datetime(2026, 1, 3, 18),
        )

        self.assertEqual(exposures[102], 801)
        self.assertEqual(
            self.db.query(VacancyMatchExposure).count(),
            1,
        )

    def test_invalid_or_excessive_date_ranges_are_rejected(self):
        with self.assertRaises(MarketplaceAnalyticsRangeError):
            self.service.report(
                date(2026, 2, 1),
                date(2026, 1, 1),
                "daily",
            )
        with self.assertRaises(MarketplaceAnalyticsRangeError):
            self.service.report(
                date(2025, 1, 1),
                date(2026, 1, 2),
                "daily",
            )
