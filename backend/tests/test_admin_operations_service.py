import unittest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.abuse_indicator import AbuseIndicator
from app.models.area import Area
from app.models.contact_request import ContactRequest
from app.models.conversation import Conversation
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.report import Report
from app.models.role import Role
from app.models.trust_verification import TrustVerificationRequest
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Vacancy
from app.models.support_case import SupportCase
from app.services.admin_operations_service import AdminOperationsService


class AdminOperationsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        users = [
            User(
                user_id=user_id,
                full_name=name,
                phone_no=f"+2782000000{user_id}",
                email=f"user{user_id}@example.test",
                is_suspended=user_id == 3,
            )
            for user_id, name in (
                (1, "Tenant One"),
                (2, "Tenant Two"),
                (3, "Restricted Tenant"),
                (4, "Landlord One"),
                (5, "Admin One"),
            )
        ]
        roles = [
            Role(role_id=1, name="tenant"),
            Role(role_id=2, name="landlord"),
            Role(role_id=3, name="admin"),
        ]
        self.db.add_all([*users, *roles])
        self.db.flush()
        self.db.add_all(
            [
                UserRole(user_id=user_id, role_id=role_id)
                for user_id, role_id in (
                    (1, 1),
                    (2, 1),
                    (3, 1),
                    (4, 2),
                    (5, 3),
                )
            ],
        )
        self.db.add(Area(area_id=1, name="Central"))
        self.db.flush()
        listing = Listing(
            listing_id=10,
            landlord_id=4,
            area_id=1,
            title="Central room",
            description="A room near the centre.",
            room_type="single_room",
            monthly_rent=Decimal("4000.00"),
            deposit_amount=Decimal("4000.00"),
            address="10 Main Road",
            date_available=date(2026, 12, 1),
            availability_status="available",
            status="active",
        )
        self.db.add(listing)
        self.db.flush()
        self.db.add_all(
            [
                Vacancy(
                    vacancy_id=20,
                    listing_id=10,
                    availability_date=date(2026, 12, 1),
                    monthly_rent=Decimal("4000.00"),
                    status="open",
                    created_at=datetime(2026, 11, 1),
                    updated_at=datetime(2026, 11, 2),
                ),
                TrustVerificationRequest(
                    request_id=30,
                    user_id=3,
                    verification_type="tenant_identity",
                    status="pending",
                    evidence_statement="Private verification evidence.",
                ),
                Report(
                    report_id=40,
                    listing_id=10,
                    tenant_id=1,
                    reason="scam",
                    status="open",
                    details="Suspicious listing details.",
                ),
                ListingModeration(
                    moderation_id=50,
                    listing_id=10,
                    admin_id=5,
                    decision="approved",
                    reason="Internal review note.",
                ),
                SupportCase(
                    case_id=60,
                    requester_user_id=1,
                    category="account_assistance",
                    subject="Account access help",
                    details="I need help signing in.",
                ),
                AbuseIndicator(
                    indicator_id=70,
                    signal_type="failed_authentication",
                    subject_type="user",
                    subject_id="3",
                    observation_count=5,
                    threshold=5,
                    window_minutes=15,
                    window_start=datetime(2026, 11, 1),
                ),
            ],
        )
        self.db.commit()
        self.service = AdminOperationsService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_overview_uses_records_and_exposes_support_queue_counts(
        self,
    ) -> None:
        overview = self.service.overview()

        self.assertEqual(overview.registered_tenants, 3)
        self.assertEqual(overview.registered_landlords, 1)
        self.assertEqual(overview.active_accounts, 4)
        self.assertEqual(overview.restricted_accounts, 1)
        self.assertEqual(overview.open_vacancies, 1)
        self.assertEqual(overview.moderated_listings, 1)
        self.assertEqual(overview.pending_verifications, 1)
        self.assertEqual(overview.outstanding_reports, 1)
        self.assertEqual(overview.open_disputes, 0)
        self.assertEqual(overview.open_support_cases, 1)
        self.assertEqual(overview.open_abuse_indicators, 1)
        self.assertFalse(overview.subscriptions.available)
        self.assertFalse(overview.payments.available)
        self.assertTrue(overview.support.available)
        self.assertEqual(overview.recent_activity[0].event_type, "listing_moderation")
        self.assertNotIn(
            "Internal review note.",
            str([entry.model_dump() for entry in overview.recent_activity]),
        )

    def test_overview_counts_only_overdue_vacancy_states(self) -> None:
        overdue_listing = Listing(
            listing_id=11,
            landlord_id=4,
            area_id=1,
            title="Expired room",
            description="A room with an expired open vacancy.",
            room_type="single_room",
            monthly_rent=Decimal("4000.00"),
            deposit_amount=Decimal("4000.00"),
            address="11 Main Road",
            date_available=date(2026, 12, 1),
            availability_status="available",
            status="active",
        )
        upcoming_listing = Listing(
            listing_id=12,
            landlord_id=4,
            area_id=1,
            title="Overdue room",
            description="A room still marked upcoming after availability.",
            room_type="single_room",
            monthly_rent=Decimal("4000.00"),
            deposit_amount=Decimal("4000.00"),
            address="12 Main Road",
            date_available=date(2026, 12, 1),
            availability_status="available",
            status="active",
        )
        self.db.add_all([overdue_listing, upcoming_listing])
        self.db.flush()
        self.db.add_all(
            [
                Vacancy(
                    vacancy_id=21,
                    listing_id=11,
                    availability_date=date(2026, 12, 1),
                    monthly_rent=Decimal("4000.00"),
                    status="open",
                    expires_at=datetime(2026, 12, 2),
                    created_at=datetime(2026, 11, 1),
                    updated_at=datetime(2026, 11, 2),
                ),
                Vacancy(
                    vacancy_id=22,
                    listing_id=12,
                    availability_date=date(2026, 12, 2),
                    monthly_rent=Decimal("4000.00"),
                    status="upcoming",
                    created_at=datetime(2026, 11, 1),
                    updated_at=datetime(2026, 11, 2),
                ),
            ],
        )
        self.db.commit()

        overview = self.service.overview(now=datetime(2026, 12, 3))

        self.assertEqual(overview.as_of, datetime(2026, 12, 3))
        self.assertEqual(overview.open_vacancies_past_expiration, 1)
        self.assertEqual(
            overview.upcoming_vacancies_past_availability_date,
            1,
        )

    def test_account_search_returns_roles_without_contact_information(self) -> None:
        results = self.service.list_users(
            query="Restricted",
            role="tenant",
            restricted=True,
            limit=20,
            offset=0,
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].user_id, 3)
        self.assertTrue(results[0].is_suspended)
        self.assertNotIn("email", results[0].model_dump())
        self.assertNotIn("phone_no", results[0].model_dump())

    def test_vacancy_search_filters_status_and_avoids_payment_data(self) -> None:
        results = self.service.list_vacancies(
            query="Central room",
            vacancy_status="open",
            limit=20,
            offset=0,
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].vacancy_id, 20)
        self.assertEqual(results[0].status, "open")
        self.assertNotIn("payment", str(results[0].model_dump()).lower())


if __name__ == "__main__":
    unittest.main()
