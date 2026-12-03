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
from app.models.matching_execution import MatchingExecution
from app.models.notification_digest_item import NotificationDigestItem
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.rental_interest import RentalInterest
from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.models.role import Role
from app.models.saved_search import SavedSearch
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.services.matching_notification_analytics_service import (
    MatchingNotificationAnalyticsRangeError,
    MatchingNotificationAnalyticsService,
)


class MatchingNotificationAnalyticsServiceTests(unittest.TestCase):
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
            MatchingExecution.__table__,
            RentalInterest.__table__,
            TenantRentalProfile.__table__,
            SavedSearch.__table__,
            NotificationOutboxEvent.__table__,
            NotificationDigestItem.__table__,
            RentalInterestNotification.__table__,
            NotificationDeliveryAttempt.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=tables)
        self.db = Session(self.engine, expire_on_commit=False)
        self._seed_records()
        self.service = MatchingNotificationAnalyticsService(self.db)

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
                ),
                User(
                    user_id=2,
                    full_name="Tenant One",
                    phone_no="+27100000002",
                    email="tenant-one@example.test",
                ),
                User(
                    user_id=3,
                    full_name="Tenant Two",
                    phone_no="+27100000003",
                    email="tenant-two@example.test",
                ),
                Role(role_id=1, name="landlord"),
                Role(role_id=2, name="tenant"),
                UserRole(user_id=1, role_id=1),
                UserRole(user_id=2, role_id=2),
                UserRole(user_id=3, role_id=2),
                Area(area_id=1, name="Central"),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                Listing(
                    listing_id=10,
                    landlord_id=1,
                    area_id=1,
                    title="Filled room",
                    description="Room details",
                    room_type="single_room",
                    monthly_rent=Decimal("4000.00"),
                    deposit_amount=Decimal("4000.00"),
                    address="1 Main Road",
                    date_available=date(2026, 1, 1),
                    status="active",
                    availability_status="available",
                    created_at=datetime(2025, 12, 1),
                    updated_at=datetime(2025, 12, 1),
                ),
                Listing(
                    listing_id=11,
                    landlord_id=1,
                    area_id=1,
                    title="Open room",
                    description="Another room",
                    room_type="single_room",
                    monthly_rent=Decimal("4200.00"),
                    deposit_amount=Decimal("4200.00"),
                    address="2 Main Road",
                    date_available=date(2026, 1, 1),
                    status="active",
                    availability_status="available",
                    created_at=datetime(2025, 12, 1),
                    updated_at=datetime(2025, 12, 1),
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                Vacancy(
                    vacancy_id=101,
                    listing_id=10,
                    availability_date=date(2026, 1, 1),
                    monthly_rent=Decimal("4000.00"),
                    status="filled",
                    created_at=datetime(2025, 12, 20),
                    updated_at=datetime(2026, 1, 5),
                    completed_at=datetime(2026, 1, 5),
                ),
                Vacancy(
                    vacancy_id=102,
                    listing_id=11,
                    availability_date=date(2026, 1, 1),
                    monthly_rent=Decimal("4200.00"),
                    status="open",
                    created_at=datetime(2025, 12, 20),
                    updated_at=datetime(2025, 12, 20),
                ),
                Occupancy(
                    occupancy_id=601,
                    vacancy_id=101,
                    listing_id=10,
                    tenant_id=2,
                    move_in_date=date(2026, 1, 5),
                    monthly_rent=Decimal("4000.00"),
                    created_at=datetime(2026, 1, 5),
                    updated_at=datetime(2026, 1, 5),
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                VacancyMatchExposure(
                    exposure_id=801,
                    tenant_id=2,
                    vacancy_id=101,
                    exposure_date=date(2026, 1, 2),
                    exposed_at=datetime(2026, 1, 2, 9),
                ),
                VacancyMatchExposure(
                    exposure_id=802,
                    tenant_id=3,
                    vacancy_id=102,
                    exposure_date=date(2026, 1, 2),
                    exposed_at=datetime(2026, 1, 2, 10),
                ),
                MatchingExecution(
                    execution_id=1,
                    direction="landlord_candidates",
                    executed_at=datetime(2026, 1, 2),
                    eligible_candidates=4,
                    returned_matches=3,
                    execution_time_ms=100,
                    scored_matches=3,
                    score_sum=Decimal("90.00"),
                    score_0_20=1,
                    score_20_40=1,
                    score_40_60=1,
                    score_60_80=0,
                    score_80_100=0,
                ),
                MatchingExecution(
                    execution_id=2,
                    direction="tenant_discovery",
                    executed_at=datetime(2026, 1, 3),
                    eligible_candidates=5,
                    returned_matches=2,
                    execution_time_ms=300,
                    scored_matches=2,
                    score_sum=Decimal("160.00"),
                    score_0_20=0,
                    score_20_40=0,
                    score_40_60=0,
                    score_60_80=1,
                    score_80_100=1,
                ),
                MatchingExecution(
                    execution_id=3,
                    direction="tenant_discovery",
                    executed_at=datetime(2026, 2, 1),
                    eligible_candidates=99,
                    returned_matches=1,
                    execution_time_ms=999,
                    scored_matches=1,
                    score_sum=Decimal("99.00"),
                    score_0_20=0,
                    score_20_40=0,
                    score_40_60=0,
                    score_60_80=0,
                    score_80_100=1,
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                ContactRequest(
                    request_id=501,
                    listing_id=10,
                    vacancy_id=101,
                    tenant_id=2,
                    match_exposure_id=801,
                    status="approved",
                    requested_at=datetime(2026, 1, 3),
                ),
                Lead(
                    lead_id=701,
                    contact_request_id=501,
                    tenant_id=2,
                    landlord_id=1,
                    listing_id=10,
                    vacancy_id=101,
                    stage="VIEWING_SCHEDULED",
                    created_at=datetime(2026, 1, 3),
                    updated_at=datetime(2026, 1, 4),
                ),
                LeadStageHistory(
                    history_id=901,
                    lead_id=701,
                    from_stage="CONTACTED",
                    to_stage="VIEWING_SCHEDULED",
                    actor_user_id=1,
                    changed_at=datetime(2026, 1, 4),
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                RentalInterestNotification(
                    notification_id=1001,
                    recipient_user_id=2,
                    vacancy_id=101,
                    listing_id=10,
                    contact_request_id=501,
                    event_key="notification-1",
                    event_type="vacancy_match",
                    title="Private notification title",
                    body="Private notification body",
                    status="sent",
                    scheduled_at=datetime(2026, 1, 2),
                    whatsapp_delivery_status="sent",
                    created_at=datetime(2026, 1, 2),
                    sent_at=datetime(2026, 1, 2, 0, 1),
                ),
                RentalInterestNotification(
                    notification_id=1002,
                    recipient_user_id=3,
                    vacancy_id=102,
                    listing_id=11,
                    event_key="notification-2",
                    event_type="vacancy_match",
                    title="Another private title",
                    body="Another private body",
                    status="sent",
                    scheduled_at=datetime(2026, 1, 2),
                    whatsapp_delivery_status="skipped",
                    created_at=datetime(2026, 1, 2),
                ),
            ],
        )
        self.db.flush()
        self.db.add_all(
            [
                NotificationDeliveryAttempt(
                    delivery_attempt_id=1,
                    notification_id=1001,
                    channel="whatsapp",
                    attempt_number=1,
                    outcome="success",
                    provider_status="sent",
                    attempted_at=datetime(2026, 1, 2, 0, 1),
                ),
                NotificationDeliveryAttempt(
                    delivery_attempt_id=2,
                    notification_id=1001,
                    channel="whatsapp",
                    attempt_number=2,
                    outcome="success",
                    provider_status="delivered",
                    provider_status_at=datetime(2026, 1, 4),
                    attempted_at=datetime(2026, 1, 4),
                ),
                NotificationDeliveryAttempt(
                    delivery_attempt_id=3,
                    notification_id=1002,
                    channel="in_app",
                    attempt_number=1,
                    outcome="failed",
                    attempted_at=datetime(2026, 1, 2, 0, 2),
                ),
            ],
        )
        self.db.commit()

    def test_aggregates_matching_scores_conversions_and_notification_outcomes(self) -> None:
        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "daily",
            now=datetime(2026, 1, 6),
        )

        self.assertEqual(report.matching.total_matches_generated, 5)
        self.assertEqual(
            [row.matches for row in report.matching.matches_by_score_range],
            [1, 1, 1, 1, 1],
        )
        self.assertEqual(report.matching.average_compatibility_score, 50)
        self.assertEqual(report.matching.average_execution_time_ms, 200)
        self.assertEqual(report.matching.eligible_tenant_candidates, 5)
        self.assertEqual(report.matching.eligible_vacancy_candidates, 4)
        self.assertEqual(report.matching.currently_stale_matches, 1)
        self.assertEqual(report.matching.match_to_enquiry.numerator, 1)
        self.assertEqual(report.matching.match_to_viewing.numerator, 1)
        self.assertEqual(
            report.matching.match_to_successful_rental.numerator,
            1,
        )

        self.assertEqual(report.notifications.notifications_generated, 2)
        self.assertEqual(report.notifications.notifications_processed, 2)
        self.assertEqual(report.notifications.retry_rate, 0.5)
        self.assertEqual(
            report.notifications.provider_confirmed_whatsapp_deliveries,
            1,
        )
        self.assertEqual(
            report.notifications.notification_to_enquiry.numerator,
            1,
        )
        whatsapp = next(
            row
            for row in report.notifications.channels
            if row.channel == "whatsapp"
        )
        in_app = next(
            row
            for row in report.notifications.channels
            if row.channel == "in_app"
        )
        self.assertEqual(whatsapp.attempts, 2)
        self.assertEqual(whatsapp.provider_confirmed_deliveries, 1)
        self.assertEqual(whatsapp.provider_confirmed_delivery_rate, 0.5)
        self.assertEqual(in_app.failed_rate, 1)
        self.assertEqual(in_app.provider_confirmed_deliveries, None)

        serialized = report.model_dump()
        self.assertNotIn("recipient_user_id", str(serialized))
        self.assertNotIn("private notification", str(serialized).lower())
        self.assertNotIn("tenant-one@example.test", str(serialized))

    def test_date_range_excludes_events_outside_the_selected_period(self) -> None:
        report = self.service.report(
            date(2026, 1, 1),
            date(2026, 1, 2),
            "daily",
            now=datetime(2026, 1, 6),
        )

        self.assertEqual(report.matching.total_matches_generated, 3)
        self.assertEqual(report.notifications.notifications_generated, 2)
        self.assertEqual(report.notifications.notifications_processed, 2)
        self.assertEqual(
            report.notifications.provider_confirmed_whatsapp_deliveries,
            0,
        )

    def test_invalid_date_range_is_rejected(self) -> None:
        with self.assertRaises(MatchingNotificationAnalyticsRangeError):
            self.service.report(
                date(2026, 2, 1),
                date(2026, 1, 1),
                "daily",
            )

