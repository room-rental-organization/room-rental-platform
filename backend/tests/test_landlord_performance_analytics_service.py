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
from app.models.user import User
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.services.landlord_performance_analytics_service import (
    LandlordAnalyticsListingNotFoundError,
    LandlordPerformanceAnalyticsService,
)


class LandlordPerformanceAnalyticsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        tables = [
            User.__table__,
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
        self.db = Session(self.engine)
        self._seed_records()
        self.service = LandlordPerformanceAnalyticsService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def _seed_records(self) -> None:
        self.db.add_all(
            [
                User(
                    user_id=user_id,
                    full_name=f"User {user_id}",
                    phone_no=f"+2710000000{user_id}",
                    email=f"user{user_id}@example.test",
                )
                for user_id in (1, 2, 3, 4)
            ],
        )
        self.db.add(Area(area_id=1, name="Central"))
        self.db.flush()
        self.db.add_all(
            [
                self._listing(10, 1, "Owner Room A"),
                self._listing(11, 1, "Owner Room B"),
                self._listing(20, 3, "Other Landlord Room"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                self._vacancy(101, 10, "filled", date(2026, 2, 1), date(2026, 3, 5)),
                self._vacancy(102, 10, "open", date(2026, 3, 10)),
                self._vacancy(103, 11, "open", date(2026, 3, 1)),
                self._vacancy(201, 20, "filled", date(2026, 2, 1), date(2026, 3, 3)),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                self._vacancy_event(1, 101, "opened", "upcoming", "open", datetime(2026, 2, 1)),
                self._vacancy_event(2, 101, "filled", "open", "filled", datetime(2026, 3, 5)),
                self._vacancy_event(3, 102, "opened", "upcoming", "open", datetime(2026, 3, 10)),
                self._vacancy_event(4, 103, "opened", "upcoming", "open", datetime(2026, 3, 1)),
                self._vacancy_event(5, 201, "opened", "upcoming", "open", datetime(2026, 2, 1), 3),
                self._vacancy_event(6, 201, "filled", "open", "filled", datetime(2026, 3, 3), 3),
            ],
        )
        self.db.add_all(
            [
                self._request(501, 10, 101, 2, "approved", datetime(2026, 3, 1, 9)),
                self._request(502, 10, 101, 4, "pending", datetime(2026, 3, 2, 9)),
                self._request(503, 10, 102, 2, "approved", datetime(2026, 3, 11, 9)),
                self._request(504, 20, 201, 4, "pending", datetime(2026, 3, 1, 9)),
                self._request(505, 11, None, 4, "pending", datetime(2026, 3, 3, 9)),
                self._request(506, 10, 102, 4, "approved", datetime(2026, 3, 12, 9)),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                self._lead(701, 501, 2, 1, 10, 101, "INTERESTED"),
                self._lead(702, 502, 4, 1, 10, 101, "NEW"),
                self._lead(703, 503, 2, 1, 10, 102, "RENTED"),
                self._lead(704, 504, 4, 3, 20, 201, "NEW"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                ContactRequestHistory(
                    history_id=1,
                    request_id=501,
                    from_status="pending",
                    to_status="approved",
                    actor_user_id=1,
                    changed_at=datetime(2026, 3, 1, 10),
                ),
                ContactRequestHistory(
                    history_id=2,
                    request_id=502,
                    from_status="pending",
                    to_status="approved",
                    actor_user_id=1,
                    changed_at=datetime(2026, 3, 5, 10),
                ),
                ContactRequestHistory(
                    history_id=3,
                    request_id=506,
                    from_status="pending",
                    to_status="approved",
                    actor_user_id=1,
                    changed_at=datetime(2026, 3, 12, 10),
                ),
                LeadStageHistory(
                    history_id=1,
                    lead_id=701,
                    from_stage="VIEWING_SCHEDULED",
                    to_stage="VIEWING_COMPLETED",
                    actor_user_id=1,
                    changed_at=datetime(2026, 3, 1, 11),
                ),
            ],
        )
        self.db.commit()

    @staticmethod
    def _listing(listing_id: int, landlord_id: int, title: str) -> Listing:
        return Listing(
            listing_id=listing_id,
            landlord_id=landlord_id,
            area_id=1,
            title=title,
            description="A private room.",
            room_type="single_room",
            monthly_rent=Decimal("4000.00"),
            deposit_amount=Decimal("4000.00"),
            address="1 Main Road",
            date_available=date(2026, 3, 1),
            status="active",
            created_at=datetime(2026, 1, 1),
            updated_at=datetime(2026, 1, 1),
        )

    @staticmethod
    def _vacancy(
        vacancy_id: int,
        listing_id: int,
        status: str,
        opened_at: date,
        completed_at: date | None = None,
    ) -> Vacancy:
        return Vacancy(
            vacancy_id=vacancy_id,
            listing_id=listing_id,
            availability_date=opened_at,
            monthly_rent=Decimal("4000.00"),
            status=status,
            created_at=datetime.combine(opened_at, datetime.min.time()),
            updated_at=datetime.combine(
                completed_at or opened_at,
                datetime.min.time(),
            ),
            completed_at=(
                datetime.combine(completed_at, datetime.min.time())
                if completed_at is not None
                else None
            ),
        )

    @staticmethod
    def _vacancy_event(
        event_id: int,
        vacancy_id: int,
        event_type: str,
        previous_status: str,
        new_status: str,
        occurred_at: datetime,
        actor_id: int = 1,
    ) -> VacancyLifecycleEvent:
        return VacancyLifecycleEvent(
            event_id=event_id,
            vacancy_id=vacancy_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_type="user",
            actor_user_id=actor_id,
            occurred_at=occurred_at,
        )

    @staticmethod
    def _request(
        request_id: int,
        listing_id: int,
        vacancy_id: int | None,
        tenant_id: int,
        status: str,
        requested_at: datetime,
    ) -> ContactRequest:
        return ContactRequest(
            request_id=request_id,
            listing_id=listing_id,
            vacancy_id=vacancy_id,
            tenant_id=tenant_id,
            status=status,
            requested_at=requested_at,
        )

    @staticmethod
    def _lead(
        lead_id: int,
        request_id: int,
        tenant_id: int,
        landlord_id: int,
        listing_id: int,
        vacancy_id: int,
        stage: str,
    ) -> Lead:
        return Lead(
            lead_id=lead_id,
            contact_request_id=request_id,
            tenant_id=tenant_id,
            landlord_id=landlord_id,
            listing_id=listing_id,
            vacancy_id=vacancy_id,
            stage=stage,
            dispute_status="none",
            created_at=datetime(2026, 3, 1),
            updated_at=datetime(2026, 3, 1),
        )

    def test_metrics_and_insights_are_scoped_and_aggregate_authoritative_data(
        self,
    ) -> None:
        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "daily",
            now=datetime(2026, 3, 31, 12),
        )

        self.assertEqual(report.metrics.current_open_vacancies, 2)
        self.assertEqual(report.metrics.upcoming_vacancies, 0)
        self.assertEqual(report.metrics.filled_vacancies, 1)
        self.assertEqual(report.metrics.enquiries, 5)
        self.assertEqual(report.metrics.relevant_vacancies, 3)
        self.assertAlmostEqual(
            report.metrics.average_enquiries_per_vacancy,
            4 / 3,
        )
        self.assertEqual(report.metrics.completed_viewings, 1)
        self.assertAlmostEqual(report.metrics.viewing_conversion_rate, 1 / 4)
        self.assertAlmostEqual(report.metrics.average_time_to_fill_days, 32)
        self.assertAlmostEqual(report.metrics.average_enquiry_response_hours, 25)
        self.assertEqual(report.metrics.active_interested_tenants, 1)
        self.assertEqual(report.metrics.unresolved_enquiries, 4)
        self.assertEqual(report.metrics.delayed_enquiry_responses, 3)
        self.assertEqual(
            report.data_quality.enquiries_without_vacancy_link,
            1,
        )
        self.assertEqual(
            report.data_quality.filled_vacancies_without_occupancy,
            1,
        )
        self.assertEqual(
            [item.vacancy_id for item in report.vacancies],
            [101, 103, 102],
        )
        self.assertIn("few_enquiries", report.vacancies[1].insights)
        self.assertIn(
            "high_interest_low_viewing_conversion",
            report.vacancies[2].insights,
        )
        self.assertNotIn("tenant_id", report.model_dump_json())
        self.assertEqual(report.scope.scope, "landlord")
        self.assertFalse(report.data_quality.preference_limitation_available)

    def test_date_range_filters_period_metrics_and_buckets(self) -> None:
        report = self.service.report(
            1,
            date(2026, 3, 2),
            date(2026, 3, 2),
            "daily",
        )

        self.assertEqual(report.metrics.enquiries, 1)
        self.assertEqual(report.metrics.completed_viewings, 0)
        self.assertEqual(report.metrics.viewing_conversion_rate, 0)
        self.assertIsNone(report.metrics.average_enquiry_response_hours)
        self.assertEqual(report.metrics.delayed_enquiry_responses, 0)
        self.assertEqual(report.buckets[0].enquiries, 1)
        self.assertEqual(report.reporting_period.end_at_exclusive, datetime(2026, 3, 3))

    def test_enquiry_cancelled_before_delay_threshold_is_not_flagged(self) -> None:
        self.db.add(
            self._request(
                507,
                10,
                102,
                3,
                "cancelled",
                datetime(2026, 3, 1, 9),
            ),
        )
        self.db.add(
            ContactRequestHistory(
                history_id=4,
                request_id=507,
                from_status="pending",
                to_status="cancelled",
                actor_user_id=3,
                changed_at=datetime(2026, 3, 1, 10),
            ),
        )
        self.db.commit()

        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "monthly",
            now=datetime(2026, 3, 31, 12),
        )

        self.assertEqual(report.metrics.delayed_enquiry_responses, 3)

    def test_listing_filter_only_returns_owned_listing_vacancies(self) -> None:
        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "weekly",
            listing_id=10,
        )

        self.assertEqual(report.scope.scope, "listing")
        self.assertEqual(report.scope.listing_title, "Owner Room A")
        self.assertEqual(report.metrics.current_open_vacancies, 1)
        self.assertEqual(
            {item.listing_id for item in report.vacancies},
            {10},
        )

    def test_property_filter_groups_owned_room_listings_by_place_id(self) -> None:
        self.db.query(Listing).filter(Listing.listing_id.in_((10, 11))).update(
            {Listing.google_place_id: "place-central"},
            synchronize_session=False,
        )
        self.db.query(Listing).filter(Listing.listing_id == 11).update(
            {Listing.address: "A different formatted address"},
            synchronize_session=False,
        )
        self.db.commit()

        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "weekly",
            property_listing_id=10,
        )

        self.assertEqual(report.scope.scope, "property")
        self.assertEqual(report.scope.property_address, "1 Main Road")
        self.assertEqual(
            {item.listing_id for item in report.vacancies},
            {10, 11},
        )
        self.assertEqual(report.metrics.current_open_vacancies, 2)

    def test_property_filter_falls_back_to_exact_address(self) -> None:
        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "weekly",
            property_listing_id=10,
        )

        self.assertEqual(
            {item.listing_id for item in report.vacancies},
            {10, 11},
        )
        self.assertEqual(report.metrics.current_open_vacancies, 2)

    def test_another_landlords_property_cannot_be_requested(self) -> None:
        with self.assertRaises(LandlordAnalyticsListingNotFoundError):
            self.service.report(
                1,
                date(2026, 3, 1),
                date(2026, 3, 31),
                "daily",
                property_listing_id=20,
            )

    def test_room_and_property_filters_cannot_be_combined(self) -> None:
        with self.assertRaises(ValueError):
            self.service.report(
                1,
                date(2026, 3, 1),
                date(2026, 3, 31),
                "daily",
                listing_id=10,
                property_listing_id=10,
            )

    def test_another_landlords_listing_cannot_be_requested(self) -> None:
        with self.assertRaises(LandlordAnalyticsListingNotFoundError):
            self.service.report(
                1,
                date(2026, 3, 1),
                date(2026, 3, 31),
                "daily",
                listing_id=20,
            )

    def test_paused_intervals_are_excluded_but_resumed_intervals_are_included(
        self,
    ) -> None:
        self.db.add_all(
            [
                self._listing(12, 1, "Paused Room"),
                self._listing(13, 1, "Resumed Room"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                self._vacancy(104, 12, "paused", date(2026, 2, 1)),
                self._vacancy(105, 13, "open", date(2026, 2, 1)),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                self._vacancy_event(7, 104, "opened", "upcoming", "open", datetime(2026, 2, 1)),
                self._vacancy_event(8, 104, "paused", "open", "paused", datetime(2026, 2, 28)),
                self._vacancy_event(9, 105, "opened", "upcoming", "open", datetime(2026, 2, 1)),
                self._vacancy_event(10, 105, "paused", "open", "paused", datetime(2026, 2, 28)),
                self._vacancy_event(11, 105, "resumed", "paused", "open", datetime(2026, 3, 15)),
            ],
        )
        self.db.commit()

        report = self.service.report(
            1,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "monthly",
        )

        vacancy_ids = {vacancy.vacancy_id for vacancy in report.vacancies}
        self.assertNotIn(104, vacancy_ids)
        self.assertIn(105, vacancy_ids)

    def test_empty_landlord_returns_null_rates_without_fabricated_values(
        self,
    ) -> None:
        report = self.service.report(
            99,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "monthly",
        )

        self.assertEqual(report.metrics.enquiries, 0)
        self.assertIsNone(report.metrics.average_enquiries_per_vacancy)
        self.assertIsNone(report.metrics.viewing_conversion_rate)
        self.assertIsNone(report.metrics.average_time_to_fill_days)
        self.assertEqual(report.vacancies, [])
