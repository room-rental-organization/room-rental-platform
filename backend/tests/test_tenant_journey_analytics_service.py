import unittest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.area import Area
from app.models.contact_request import ContactRequest
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.role import Role
from app.models.saved_listing import SavedListing
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_locations,
)
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.tenant_journey_analytics import (
    TenantJourneyAnalyticsResponse,
)
from app.services.tenant_journey_analytics_service import (
    TenantJourneyAnalyticsRangeError,
    TenantJourneyAnalyticsService,
)


class TenantJourneyAnalyticsServiceTests(unittest.TestCase):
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
            VacancyMatchExposure.__table__,
            ContactRequest.__table__,
            Lead.__table__,
            LeadStageHistory.__table__,
            TenantRentalProfile.__table__,
            tenant_rental_profile_locations,
            SavedListing.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=tables)
        self.db = Session(self.engine)
        self._seed_records()
        self.service = TenantJourneyAnalyticsService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def _seed_records(self) -> None:
        self.db.add_all(
            [
                User(
                    user_id=1,
                    full_name="Tenant One",
                    phone_no="+27100000001",
                    email="tenant-one@example.test",
                    created_at=datetime(2026, 1, 1),
                ),
                User(
                    user_id=2,
                    full_name="Tenant Two",
                    phone_no="+27100000002",
                    email="tenant-two@example.test",
                    created_at=datetime(2026, 1, 2),
                ),
                User(
                    user_id=3,
                    full_name="Landlord",
                    phone_no="+27100000003",
                    email="landlord@example.test",
                    created_at=datetime(2025, 12, 1),
                ),
                Role(role_id=1, name="tenant"),
                Role(role_id=2, name="landlord"),
                UserRole(user_id=1, role_id=1),
                UserRole(user_id=2, role_id=1),
                UserRole(user_id=3, role_id=2),
                Area(area_id=1, name="Central"),
            ],
        )
        self.db.flush()
        self.db.add(
            Listing(
                listing_id=10,
                landlord_id=3,
                area_id=1,
                title="Room",
                description="Room details",
                room_type="single_room",
                monthly_rent=Decimal("4000.00"),
                deposit_amount=Decimal("4000.00"),
                address="1 Main Road",
                date_available=date(2026, 1, 1),
                status="active",
                created_at=datetime(2025, 12, 1),
                updated_at=datetime(2025, 12, 1),
            ),
        )
        self.db.add(
            Vacancy(
                vacancy_id=101,
                listing_id=10,
                availability_date=date(2026, 1, 1),
                monthly_rent=Decimal("4000.00"),
                status="filled",
                completed_at=datetime(2026, 1, 10),
                created_at=datetime(2026, 1, 1),
                updated_at=datetime(2026, 1, 10),
            ),
        )
        self.db.add(
            Vacancy(
                vacancy_id=102,
                listing_id=10,
                availability_date=date(2026, 1, 15),
                monthly_rent=Decimal("4000.00"),
                status="open",
                created_at=datetime(2026, 1, 5),
                updated_at=datetime(2026, 1, 5),
            ),
        )
        self.db.flush()
        self.db.add_all(
            [
                TenantRentalProfile(
                    profile_id=201,
                    tenant_id=1,
                    maximum_budget=Decimal("5000.00"),
                    expected_move_in_date=date(2026, 2, 1),
                    participation_status="active",
                    consent_version="1",
                    consented_at=datetime(2026, 1, 3),
                    created_at=datetime(2026, 1, 2),
                    updated_at=datetime(2026, 1, 3),
                ),
                TenantRentalProfile(
                    profile_id=202,
                    tenant_id=2,
                    maximum_budget=None,
                    expected_move_in_date=date(2026, 2, 1),
                    participation_status="inactive",
                    created_at=datetime(2026, 1, 5),
                    updated_at=datetime(2026, 1, 5),
                ),
                SavedListing(
                    saved_listing_id=301,
                    tenant_id=1,
                    listing_id=10,
                    created_at=datetime(2026, 1, 4),
                ),
                VacancyMatchExposure(
                    exposure_id=401,
                    tenant_id=1,
                    vacancy_id=101,
                    exposure_date=date(2026, 1, 4),
                    exposed_at=datetime(2026, 1, 4, 9),
                ),
                VacancyMatchExposure(
                    exposure_id=402,
                    tenant_id=1,
                    vacancy_id=101,
                    exposure_date=date(2026, 1, 5),
                    exposed_at=datetime(2026, 1, 5, 9),
                ),
                ContactRequest(
                    request_id=501,
                    listing_id=10,
                    vacancy_id=101,
                    tenant_id=1,
                    status="approved",
                    requested_at=datetime(2026, 1, 4, 10),
                ),
                ContactRequest(
                    request_id=502,
                    listing_id=10,
                    vacancy_id=101,
                    tenant_id=2,
                    status="rejected",
                    requested_at=datetime(2026, 1, 5, 10),
                ),
                ContactRequest(
                    request_id=503,
                    listing_id=10,
                    vacancy_id=102,
                    tenant_id=2,
                    status="pending",
                    requested_at=datetime(2026, 1, 7, 10),
                ),
            ],
        )
        self.db.flush()
        self.db.execute(
            tenant_rental_profile_locations.insert().values(
                profile_id=201,
                area_id=1,
            ),
        )
        self.db.add(
            Lead(
                lead_id=601,
                contact_request_id=501,
                tenant_id=1,
                landlord_id=3,
                listing_id=10,
                vacancy_id=101,
                stage="RENTED",
                rented_at=datetime(2026, 1, 10, 12),
                created_at=datetime(2026, 1, 4, 10),
                updated_at=datetime(2026, 1, 10, 12),
            ),
        )
        self.db.add(
            Lead(
                lead_id=602,
                contact_request_id=503,
                tenant_id=2,
                landlord_id=3,
                listing_id=10,
                vacancy_id=102,
                stage="VIEWING_SCHEDULED",
                created_at=datetime(2026, 1, 7, 10),
                updated_at=datetime(2026, 1, 8, 10),
            ),
        )
        self.db.flush()
        self.db.add_all(
            [
                LeadStageHistory(
                    history_id=701,
                    lead_id=601,
                    from_stage="NEW",
                    to_stage="VIEWING_SCHEDULED",
                    actor_user_id=3,
                    changed_at=datetime(2026, 1, 6, 10),
                ),
                LeadStageHistory(
                    history_id=702,
                    lead_id=601,
                    from_stage="INTERESTED",
                    to_stage="RENTED",
                    actor_user_id=3,
                    changed_at=datetime(2026, 1, 10, 12),
                ),
                LeadStageHistory(
                    history_id=703,
                    lead_id=602,
                    from_stage="CONTACTED",
                    to_stage="VIEWING_SCHEDULED",
                    actor_user_id=3,
                    changed_at=datetime(2026, 1, 8, 10),
                ),
                Occupancy(
                    occupancy_id=801,
                    vacancy_id=101,
                    listing_id=10,
                    tenant_id=1,
                    move_in_date=date(2026, 1, 10),
                    monthly_rent=Decimal("4000.00"),
                    created_at=datetime(2026, 1, 10, 12),
                    updated_at=datetime(2026, 1, 10, 12),
                ),
            ],
        )
        self.db.commit()

    def test_funnel_uses_available_events_and_aggregate_outcomes(self) -> None:
        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "monthly",
            now=datetime(2026, 1, 31, 12),
        )

        self.assertEqual(report.counts.tenant_registrations, 2)
        self.assertEqual(report.counts.rental_profiles_created, 2)
        self.assertEqual(report.counts.currently_complete_profiles, 1)
        self.assertEqual(report.counts.ready_to_move_activations, 1)
        self.assertEqual(report.counts.discovered_vacancies, 1)
        self.assertIsNone(report.counts.vacancy_detail_views)
        self.assertEqual(report.counts.saved_listing_records, 1)
        self.assertIsNone(report.counts.saved_vacancy_events)
        self.assertEqual(report.counts.enquiries, 3)
        self.assertEqual(report.counts.viewings_arranged, 2)
        self.assertEqual(report.counts.successful_rental_outcomes, 1)
        coverage = {item.event: item for item in report.event_coverage}
        self.assertFalse(coverage["saved_search_execution"].available)
        self.assertIn(
            "not treated as a vacancy discovery",
            coverage["saved_search_execution"].limitation,
        )

        self.assertEqual(report.metrics.profile_completion.numerator, 1)
        self.assertEqual(report.metrics.profile_completion.denominator, 2)
        self.assertEqual(report.metrics.profile_completion.rate, 0.5)
        self.assertEqual(report.metrics.profile_completion.measurement, "current_snapshot")
        self.assertEqual(report.metrics.ready_to_move_activation.rate, 0.5)
        self.assertEqual(report.metrics.enquiry_to_viewing.rate, 1.0)
        self.assertEqual(report.metrics.viewing_to_successful_outcome.rate, 0.5)
        self.assertFalse(report.metrics.vacancy_detail_to_enquiry.available)
        self.assertIsNone(report.metrics.vacancy_detail_to_enquiry.rate)
        self.assertFalse(report.metrics.saved_vacancy_to_enquiry.available)
        self.assertIsNone(report.metrics.tenant_time_to_find_accommodation_days)
        self.assertFalse(report.metrics.tenant_time_to_find_available)
        self.assertEqual(
            report.data_quality.enquiries_without_lead_stage_history,
            1,
        )
        self.assertFalse(report.data_quality.saved_listing_history_is_complete)
        self.assertFalse(report.data_quality.profile_completion_event_available)
        self.assertNotIn("tenant_id", report.model_dump_json())
        self.assertNotIn("phone_no", report.model_dump_json())

    def test_rented_lead_without_occupancy_is_not_a_successful_outcome(
        self,
    ) -> None:
        lead = self.db.get(Lead, 602)
        assert lead is not None
        lead.stage = "RENTED"
        lead.rented_at = datetime(2026, 1, 12, 12)
        self.db.add(
            LeadStageHistory(
                history_id=704,
                lead_id=602,
                from_stage="VIEWING_SCHEDULED",
                to_stage="RENTED",
                actor_user_id=3,
                changed_at=datetime(2026, 1, 12, 12),
            ),
        )
        self.db.commit()

        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "monthly",
            now=datetime(2026, 1, 31, 12),
        )

        self.assertEqual(report.counts.enquiries, 3)
        self.assertEqual(report.counts.successful_rental_outcomes, 1)
        self.assertEqual(
            report.metrics.viewing_to_successful_outcome.numerator,
            1,
        )

    def test_date_range_excludes_events_at_exclusive_end(self) -> None:
        self.db.add(
            User(
                user_id=4,
                full_name="Boundary tenant",
                phone_no="+27100000004",
                email="boundary@example.test",
                created_at=datetime(2026, 2, 1),
            ),
        )
        self.db.flush()
        self.db.add(UserRole(user_id=4, role_id=1))
        self.db.commit()

        report = self.service.report(
            date(2026, 1, 31),
            date(2026, 1, 31),
            "daily",
        )

        self.assertEqual(report.counts.tenant_registrations, 0)
        self.assertEqual(report.counts.rental_profiles_created, 0)
        self.assertEqual(report.counts.enquiries, 0)

    def test_invalid_date_range_is_rejected(self) -> None:
        with self.assertRaises(TenantJourneyAnalyticsRangeError):
            self.service.report(
                date(2026, 2, 1),
                date(2026, 1, 1),
                "daily",
            )

    def test_incomplete_history_does_not_create_conversion_values(self) -> None:
        report: TenantJourneyAnalyticsResponse = self.service.report(
            date(2026, 2, 1),
            date(2026, 2, 28),
            "monthly",
        )

        self.assertIsNone(report.metrics.profile_completion.rate)
        self.assertIsNone(report.metrics.ready_to_move_activation.rate)
        self.assertIsNone(report.metrics.enquiry_to_viewing.rate)
        self.assertIsNone(report.metrics.viewing_to_successful_outcome.rate)
        self.assertIsNone(report.metrics.vacancy_detail_to_enquiry.rate)
        self.assertIsNone(report.metrics.saved_vacancy_to_enquiry.rate)
