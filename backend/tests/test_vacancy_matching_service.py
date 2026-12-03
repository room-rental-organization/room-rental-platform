import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.amenity import Amenity
from app.models.area import Area
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.matching_execution import MatchingExecution
from app.models.role import Role
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.user import User
from app.models.trust_verification import TrustVerificationRequest
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.schemas.tenant_rental_profile import TenantRentalProfileUpdateRequest
from app.schemas.vacancy import (
    VacancyCompletionRequest,
    VacancyUpdateRequest,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)
from app.services.vacancy_matching_service import (
    VacancyMatchingForbiddenError,
    VacancyMatchingNotFoundError,
    VacancyMatchingService,
    VacancyMatchingUnavailableError,
)
from app.services.vacancy_service import VacancyService


class VacancyMatchingServiceTests(unittest.TestCase):
    TODAY = date(2026, 12, 1)
    NOW = datetime(2026, 12, 1, 12, 0)

    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.landlord = User(
            user_id=8,
            full_name="Landlord",
            phone_no="+27123456789",
            email="landlord@example.com",
        )
        self.tenant_role = Role(role_id=1, name="tenant")
        self.landlord_role = Role(role_id=2, name="landlord")
        self.central = Area(area_id=3, name="Central")
        self.other_area = Area(area_id=4, name="Other")
        self.parking = Amenity(amenity_id=5, name="Parking")
        self.wifi = Amenity(amenity_id=6, name="Wi-Fi")
        self.listing = Listing(
            listing_id=12,
            landlord_id=8,
            area_id=3,
            title="Garden room",
            description="A private room.",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="10 Main Road",
            date_available=self.TODAY,
            availability_status="available",
            status="active",
            amenities=[self.parking],
        )
        self.vacancy = Vacancy(
            vacancy_id=21,
            listing_id=12,
            availability_date=date(2026, 12, 15),
            monthly_rent=Decimal("4500.00"),
            status="open",
            expires_at=None,
            completed_at=None,
            created_at=datetime(2026, 12, 1, 8),
            updated_at=datetime(2026, 12, 1, 8),
        )
        self.db.add_all(
            [
                self.landlord,
                self.tenant_role,
                self.landlord_role,
                self.central,
                self.other_area,
                self.parking,
                self.wifi,
                self.listing,
                self.vacancy,
                UserRole(user_id=8, role_id=2),
                ListingModeration(
                    moderation_id=31,
                    listing_id=12,
                    admin_id=8,
                    decision="approved",
                    reason=None,
                    decided_at=datetime(2026, 12, 1, 9),
                ),
            ],
        )
        self.db.commit()
        self.service = VacancyMatchingService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def add_profile(
        self,
        profile_id: int,
        *,
        status: str = "active",
        consent_version: str = "v1",
        consented: bool = True,
        minimum_budget: Decimal | None = Decimal("4000.00"),
        maximum_budget: Decimal | None = Decimal("5000.00"),
        room_type: str | None = "single_room",
        expected_move_in_date: date | None = None,
        locations: list[Area] | None = None,
        required_amenities: list[Amenity] | None = None,
        tenant_role: bool = True,
    ) -> TenantRentalProfile:
        tenant_id = profile_id + 100
        tenant = User(
            user_id=tenant_id,
            full_name=f"Tenant {tenant_id}",
            phone_no=f"+2712345{tenant_id:04}",
            email=f"tenant{tenant_id}@example.com",
        )
        profile = TenantRentalProfile(
            profile_id=profile_id,
            tenant_id=tenant_id,
            minimum_budget=minimum_budget,
            maximum_budget=maximum_budget,
            preferred_room_type=room_type,
            expected_move_in_date=(
                expected_move_in_date
                if expected_move_in_date is not None
                else self.vacancy.availability_date
            ),
            expected_duration_months=12,
            participation_status=status,
            consent_version=consent_version if consented else None,
            consented_at=(
                datetime(2026, 11, 1, tzinfo=timezone.utc)
                if consented
                else None
            ),
            preferred_locations=(
                [self.central] if locations is None else locations
            ),
            required_amenities=(
                [self.parking]
                if required_amenities is None
                else required_amenities
            ),
        )
        self.db.add_all([tenant, profile])
        if tenant_role:
            self.db.add(
                UserRole(user_id=tenant_id, role_id=self.tenant_role.role_id),
            )
        self.db.flush()
        return profile

    def find_matches(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        minimum_score: Decimal | None = None,
    ):
        return self.service.find_for_landlord(
            self.vacancy.vacancy_id,
            self.landlord.user_id,
            limit=limit,
            offset=offset,
            today=self.TODAY,
            now=self.NOW,
            minimum_score=minimum_score,
        )

    def find_matches_for_tenant(
        self,
        tenant_id: int,
        *,
        limit: int = 20,
        offset: int = 0,
        minimum_score: Decimal | None = None,
        area_id: int | None = None,
        maximum_rent: Decimal | None = None,
        room_type: str | None = None,
    ):
        return self.service.find_for_tenant(
            tenant_id,
            limit=limit,
            offset=offset,
            today=self.TODAY,
            now=self.NOW,
            minimum_score=minimum_score,
            area_id=area_id,
            maximum_rent=maximum_rent,
            room_type=room_type,
        )

    def test_matching_requests_persist_anonymous_execution_aggregates(
        self,
    ) -> None:
        profile = self.add_profile(1)

        self.find_matches_for_tenant(profile.tenant_id)
        self.service.find_for_landlord(
            self.vacancy.vacancy_id,
            self.landlord.user_id,
            limit=10,
            offset=0,
            today=self.TODAY,
            now=self.NOW,
        )

        executions = self.db.scalars(
            select(MatchingExecution).order_by(
                MatchingExecution.execution_id,
            ),
        ).all()
        self.assertEqual(
            [execution.direction for execution in executions],
            ["tenant_discovery", "landlord_candidates"],
        )
        self.assertTrue(
            all(execution.returned_matches == 1 for execution in executions),
        )
        self.assertTrue(
            all(
                execution.score_0_20
                + execution.score_20_40
                + execution.score_40_60
                + execution.score_60_80
                + execution.score_80_100
                == execution.returned_matches
                for execution in executions
            ),
        )

    def add_second_listing_and_vacancy(self) -> Vacancy:
        listing = Listing(
            listing_id=13,
            landlord_id=self.landlord.user_id,
            area_id=self.central.area_id,
            title="Shared room",
            description="A shared room.",
            room_type="shared_room",
            monthly_rent=Decimal("4700.00"),
            deposit_amount=Decimal("4700.00"),
            address="12 Main Road",
            date_available=self.TODAY,
            availability_status="available",
            status="active",
            amenities=[self.parking],
        )
        vacancy = Vacancy(
            vacancy_id=22,
            listing_id=13,
            availability_date=date(2026, 12, 20),
            monthly_rent=Decimal("4700.00"),
            status="open",
        )
        self.db.add_all(
            [
                listing,
                vacancy,
                ListingModeration(
                    moderation_id=32,
                    listing_id=13,
                    admin_id=self.landlord.user_id,
                    decision="approved",
                    reason=None,
                    decided_at=datetime(2026, 12, 1, 10),
                ),
            ],
        )
        self.db.flush()
        return vacancy

    def test_exact_preferences_receive_full_score_without_identity_fields(
        self,
    ) -> None:
        self.add_profile(1)
        self.db.commit()

        page = self.find_matches()

        self.assertEqual(page.total, 1)
        match = page.items[0]
        self.assertEqual(match.compatibility_score, Decimal("100.00"))
        self.assertEqual(
            [criterion.points_awarded for criterion in match.criteria],
            [
                Decimal("35"),
                Decimal("30"),
                Decimal("20"),
                Decimal("15.00"),
            ],
        )
        self.assertEqual(
            match.criteria[0].explanation,
            "Location matches one of the tenant's preferred areas.",
        )
        self.assertNotIn("profile_id", match.profile.model_dump())
        self.assertNotIn("tenant_id", match.profile.model_dump())
        self.assertNotIn("email", match.profile.model_dump())
        self.assertNotIn("phone_no", match.profile.model_dump())

    def test_soft_mismatches_and_below_minimum_budget_are_scored(self) -> None:
        self.add_profile(
            1,
            minimum_budget=Decimal("5000.00"),
            maximum_budget=Decimal("6000.00"),
            room_type="shared_room",
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=15),
            locations=[self.other_area],
        )
        self.db.commit()

        match = self.find_matches().items[0]

        self.assertEqual(match.compatibility_score, Decimal("34.50"))
        self.assertEqual(match.criteria[0].points_awarded, Decimal("0"))
        self.assertEqual(match.criteria[1].points_awarded, Decimal("27.00"))
        self.assertEqual(match.criteria[2].points_awarded, Decimal("0"))
        self.assertEqual(match.criteria[3].points_awarded, Decimal("7.50"))
        self.assertIn("below the tenant's preferred minimum", match.criteria[1].explanation)

    def test_landlord_matches_include_safe_authoritative_tenant_trust(self) -> None:
        self.add_profile(1)
        tenant = self.db.get(User, 101)
        now = datetime.now(timezone.utc)
        tenant.phone_verified_at = now
        tenant.phone_verified_expires_at = now + timedelta(days=30)
        self.db.add(
            TrustVerificationRequest(
                request_id=71,
                user_id=101,
                verification_type="tenant_identity",
                status="approved",
                evidence_statement="Private evidence is stored securely.",
                reviewed_at=now,
                expires_at=now + timedelta(days=30),
            ),
        )
        self.db.commit()

        match = self.find_matches().items[0]
        payload = match.model_dump()

        self.assertEqual(match.tenant_trust.phone_status, "verified")
        self.assertEqual(match.tenant_trust.identity_status, "verified")
        self.assertIsNotNone(match.tenant_trust.identity_confirmed_at)
        self.assertNotIn("tenant_id", payload)
        self.assertNotIn("phone_no", payload)
        self.assertNotIn("evidence_statement", payload)

    def test_profiles_without_optional_preferences_are_not_penalized(self) -> None:
        self.add_profile(
            1,
            minimum_budget=None,
            room_type=None,
            required_amenities=[],
        )
        self.db.commit()

        match = self.find_matches().items[0]

        self.assertEqual(match.criteria[1].points_awarded, Decimal("30"))
        self.assertEqual(match.criteria[2].points_awarded, Decimal("20"))
        self.assertIn("criterion is neutral", match.criteria[2].explanation)

    def test_eligibility_filters_and_score_ordered_pagination(self) -> None:
        self.add_profile(1)
        self.add_profile(2, status="paused")
        self.add_profile(3, status="inactive")
        self.add_profile(4, consent_version="old")
        self.add_profile(5, maximum_budget=Decimal("4400.00"))
        self.add_profile(
            6,
            expected_move_in_date=self.vacancy.availability_date
            - timedelta(days=1),
        )
        self.add_profile(
            7,
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=31),
        )
        self.add_profile(8, required_amenities=[self.wifi])
        self.add_profile(9, tenant_role=False)
        self.add_profile(
            10,
            locations=[self.other_area],
            minimum_budget=Decimal("5000.00"),
            maximum_budget=Decimal("6000.00"),
            room_type="shared_room",
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=15),
        )
        self.add_profile(11, maximum_budget=None)
        self.add_profile(
            12,
            minimum_budget=Decimal("0.00"),
            maximum_budget=Decimal("0.00"),
        )
        self.add_profile(13, locations=[])
        incomplete_date_profile = self.add_profile(14)
        incomplete_date_profile.expected_move_in_date = None
        self.db.commit()

        first_page = self.find_matches(limit=1)
        second_page = self.find_matches(limit=1, offset=1)

        self.assertEqual(first_page.total, 2)
        self.assertEqual(first_page.items[0].compatibility_score, Decimal("100.00"))
        self.assertTrue(first_page.has_more)
        self.assertEqual(second_page.items[0].compatibility_score, Decimal("34.50"))
        self.assertFalse(second_page.has_more)

    def test_landlord_minimum_score_filter_is_applied_before_pagination(
        self,
    ) -> None:
        self.add_profile(1)
        self.add_profile(
            2,
            locations=[self.other_area],
            minimum_budget=Decimal("5000.00"),
            maximum_budget=Decimal("6000.00"),
            room_type="shared_room",
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=15),
        )
        self.db.commit()

        page = self.find_matches(limit=1, minimum_score=40)

        self.assertEqual(page.total, 1)
        self.assertEqual(page.items[0].compatibility_score, Decimal("100.00"))
        self.assertFalse(page.has_more)

    def test_expired_or_non_open_vacancy_is_unavailable(self) -> None:
        expired_at = datetime(2026, 12, 16, 11, 59)
        self.vacancy.expires_at = expired_at
        self.db.commit()

        with self.assertRaises(VacancyMatchingUnavailableError):
            self.service.find_for_landlord(
                self.vacancy.vacancy_id,
                self.landlord.user_id,
                limit=20,
                offset=0,
                today=self.TODAY,
                now=expired_at + timedelta(seconds=1),
            )

        self.vacancy.expires_at = None
        self.vacancy.status = "paused"
        self.db.commit()
        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches()

    def test_unapproved_listing_and_non_owner_are_rejected(self) -> None:
        self.db.query(ListingModeration).filter_by(
            moderation_id=31,
        ).update({"decision": "rejected"})
        self.db.commit()
        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches()

        with self.assertRaises(VacancyMatchingForbiddenError):
            self.service.find_for_landlord(
                self.vacancy.vacancy_id,
                999,
                limit=20,
                offset=0,
                today=self.TODAY,
                now=self.NOW,
            )

    def test_thirty_day_boundary_is_eligible_with_zero_date_points(self) -> None:
        self.add_profile(
            1,
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=30),
        )
        self.db.commit()

        match = self.find_matches().items[0]

        self.assertEqual(match.criteria[3].points_awarded, Decimal("0.00"))
        self.assertEqual(match.compatibility_score, Decimal("85.00"))

    def test_tenant_move_in_window_includes_day_30_but_not_day_31(self) -> None:
        profile = self.add_profile(
            1,
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=30),
        )
        self.db.commit()

        boundary_match = self.find_matches_for_tenant(profile.tenant_id)
        self.assertEqual(boundary_match.total, 1)
        self.assertEqual(
            boundary_match.items[0].criteria[3].points_awarded,
            Decimal("0.00"),
        )

        profile.expected_move_in_date = (
            self.vacancy.availability_date + timedelta(days=31)
        )
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

    def test_tenant_matches_are_score_ordered_paginated_and_privacy_limited(
        self,
    ) -> None:
        profile = self.add_profile(
            1,
            expected_move_in_date=date(2026, 12, 25),
        )
        self.add_second_listing_and_vacancy()
        now = datetime.now(timezone.utc)
        self.db.add(
            TrustVerificationRequest(
                request_id=72,
                user_id=self.landlord.user_id,
                listing_id=self.listing.listing_id,
                verification_type="property_authorization",
                status="approved",
                evidence_statement="Private property evidence.",
                reviewed_at=now - timedelta(days=366),
                expires_at=now - timedelta(days=1),
            ),
        )
        self.db.commit()

        first_page = self.find_matches_for_tenant(profile.tenant_id, limit=1)
        second_page = self.find_matches_for_tenant(
            profile.tenant_id,
            limit=1,
            offset=1,
        )

        self.assertEqual(first_page.total, 2)
        self.assertEqual(
            first_page.items[0].compatibility_score,
            Decimal("95.00"),
        )
        self.assertEqual(
            second_page.items[0].compatibility_score,
            Decimal("77.50"),
        )
        self.assertEqual(first_page.items[0].area_name, "Central")
        self.assertEqual(
            first_page.items[0].vacancy_status,
            "open",
        )
        self.assertEqual(
            first_page.items[0].landlord_trust.listing_moderation_status,
            "approved",
        )
        self.assertEqual(
            first_page.items[0].landlord_trust.identity_status,
            "unverified",
        )
        self.assertEqual(
            first_page.items[0].landlord_trust.property_authorization_status,
            "expired",
        )
        trust = first_page.items[0].landlord_trust
        self.assertIsNotNone(trust.property_authorization_confirmed_at)
        self.assertNotIn("address", first_page.items[0].model_dump())
        self.assertNotIn("landlord_id", first_page.items[0].model_dump())
        self.assertNotIn("phone_no", first_page.items[0].model_dump())
        self.assertTrue(first_page.has_more)
        self.assertFalse(second_page.has_more)

    def test_tenant_match_filters_narrow_results_before_pagination(self) -> None:
        profile = self.add_profile(
            1,
            expected_move_in_date=date(2026, 12, 25),
        )
        second_vacancy = self.add_second_listing_and_vacancy()
        self.db.commit()

        high_score = self.find_matches_for_tenant(
            profile.tenant_id,
            minimum_score=Decimal("90.00"),
        )
        rent_limited = self.find_matches_for_tenant(
            profile.tenant_id,
            maximum_rent=Decimal("4600.00"),
        )
        room_type_limited = self.find_matches_for_tenant(
            profile.tenant_id,
            room_type="shared_room",
        )
        area_limited = self.find_matches_for_tenant(
            profile.tenant_id,
            area_id=self.other_area.area_id,
        )

        self.assertEqual(high_score.total, 1)
        self.assertEqual(high_score.items[0].vacancy_id, self.vacancy.vacancy_id)
        self.assertEqual(rent_limited.total, 1)
        self.assertEqual(room_type_limited.total, 1)
        self.assertEqual(
            room_type_limited.items[0].vacancy_id,
            second_vacancy.vacancy_id,
        )
        self.assertEqual(area_limited.total, 0)

    def test_tenant_matches_require_an_existing_active_current_profile(
        self,
    ) -> None:
        with self.assertRaises(VacancyMatchingNotFoundError):
            self.find_matches_for_tenant(999)

        paused = self.add_profile(1, status="paused")
        stale = self.add_profile(2, consent_version="old")
        incomplete = self.add_profile(3, maximum_budget=None)
        self.db.commit()

        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches_for_tenant(paused.tenant_id)
        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches_for_tenant(stale.tenant_id)
        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches_for_tenant(incomplete.tenant_id)

    def test_tenant_matches_exclude_unavailable_and_unapproved_vacancies(
        self,
    ) -> None:
        profile = self.add_profile(1)
        self.db.commit()

        self.NOW = datetime(2026, 12, 15, 12, 0)
        self.vacancy.expires_at = datetime(2026, 12, 15, 11, 59)
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        self.vacancy.expires_at = None
        self.vacancy.status = "paused"
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        self.vacancy.status = "open"
        self.listing.status = "taken"
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        self.listing.status = "active"
        self.db.add(
            ListingModeration(
                moderation_id=32,
                listing_id=self.listing.listing_id,
                admin_id=self.landlord.user_id,
                decision="rejected",
                reason=None,
                decided_at=self.NOW,
            ),
        )
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        self.db.add(
            ListingModeration(
                moderation_id=33,
                listing_id=self.listing.listing_id,
                admin_id=self.landlord.user_id,
                decision="approved",
                reason=None,
                decided_at=self.NOW,
            ),
        )
        self.db.commit()
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            1,
        )

    def test_tenant_matches_exclude_terminal_vacancy_states(self) -> None:
        profile = self.add_profile(1)
        self.db.commit()

        for status in ("filled", "cancelled", "expired"):
            with self.subTest(status=status):
                self.vacancy.status = status
                self.vacancy.completed_at = self.NOW
                self.db.commit()

                self.assertEqual(
                    self.find_matches_for_tenant(profile.tenant_id).total,
                    0,
                )

                self.vacancy.status = "open"
                self.vacancy.completed_at = None
                self.db.commit()

    def test_never_consented_profile_is_not_discoverable(self) -> None:
        self.add_profile(1, status="inactive", consented=False)
        self.add_profile(2)
        self.db.commit()

        page = self.find_matches()

        self.assertEqual(page.total, 1)
        self.assertIsNone(
            self.db.get(TenantRentalProfile, 1).consented_at,
        )

    def test_profile_and_vacancy_updates_recalculate_matches_immediately(
        self,
    ) -> None:
        profile = self.add_profile(
            1,
            expected_move_in_date=self.vacancy.availability_date
            + timedelta(days=10),
        )
        self.db.commit()
        tenant_profiles = TenantRentalProfileService(self.db)
        vacancies = VacancyService(self.db)

        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            1,
        )

        tenant_profiles.update_preferences(
            profile.tenant_id,
            TenantRentalProfileUpdateRequest(
                maximum_budget=Decimal("4400.00"),
            ),
        )
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        tenant_profiles.update_preferences(
            profile.tenant_id,
            TenantRentalProfileUpdateRequest(
                maximum_budget=Decimal("5000.00"),
            ),
        )
        vacancies.update(
            self.vacancy.vacancy_id,
            self.landlord.user_id,
            VacancyUpdateRequest(monthly_rent=Decimal("5100.00")),
            today=self.TODAY,
        )
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )

        vacancies.update(
            self.vacancy.vacancy_id,
            self.landlord.user_id,
            VacancyUpdateRequest(monthly_rent=Decimal("4900.00")),
            today=self.TODAY,
        )
        event_count = self.db.scalar(
            select(func.count(VacancyLifecycleEvent.event_id)),
        )
        first_request = self.find_matches_for_tenant(profile.tenant_id)
        second_request = self.find_matches_for_tenant(profile.tenant_id)
        self.assertEqual(first_request.total, 1)
        self.assertEqual(second_request.total, 1)
        self.assertEqual(
            self.db.scalar(
                select(func.count(VacancyLifecycleEvent.event_id)),
            ),
            event_count,
        )

        vacancies.complete(
            self.vacancy.vacancy_id,
            self.landlord.user_id,
            VacancyCompletionRequest(
                tenant_id=profile.tenant_id,
                move_in_date=self.vacancy.availability_date,
            ),
        )
        self.assertEqual(
            self.find_matches_for_tenant(profile.tenant_id).total,
            0,
        )
        with self.assertRaises(VacancyMatchingUnavailableError):
            self.find_matches()
        self.assertEqual(
            self.db.scalar(
                select(func.count(Occupancy.occupancy_id)).where(
                    Occupancy.vacancy_id == self.vacancy.vacancy_id,
                ),
            ),
            1,
        )

    def test_pause_and_withdraw_remove_profiles_from_landlord_matches(
        self,
    ) -> None:
        profile = self.add_profile(1)
        self.db.commit()
        tenant_profiles = TenantRentalProfileService(self.db)

        self.assertEqual(self.find_matches().total, 1)
        tenant_profiles.pause(profile.tenant_id)
        self.assertEqual(self.find_matches().total, 0)

        tenant_profiles.reactivate(profile.tenant_id)
        self.assertEqual(self.find_matches().total, 1)
        tenant_profiles.withdraw(profile.tenant_id)
        self.assertEqual(self.find_matches().total, 0)
        self.assertIsNotNone(self.db.get(TenantRentalProfile, profile.profile_id))

    def test_matching_pagination_and_query_count_scale_with_pages_not_rows(
        self,
    ) -> None:
        profile = self.add_profile(
            1,
            expected_move_in_date=date(2027, 1, 14),
        )
        for index in range(80):
            listing_id = 1000 + index
            self.db.add(
                Listing(
                    listing_id=listing_id,
                    landlord_id=self.landlord.user_id,
                    area_id=self.central.area_id,
                    title=f"Room {index}",
                    description="A room.",
                    room_type="single_room",
                    monthly_rent=Decimal("4500.00"),
                    deposit_amount=Decimal("4500.00"),
                    address=f"{index} Main Road",
                    date_available=self.TODAY,
                    availability_status="available",
                    status="active",
                    amenities=[self.parking],
                ),
            )
            self.db.add(
                Vacancy(
                    vacancy_id=2000 + index,
                    listing_id=listing_id,
                    availability_date=date(2026, 12, 20),
                    monthly_rent=Decimal("4500.00"),
                    status="open",
                ),
            )
            self.db.add(
                ListingModeration(
                    moderation_id=3000 + index,
                    listing_id=listing_id,
                    admin_id=self.landlord.user_id,
                    decision="approved",
                    decided_at=datetime(2026, 12, 1, 10),
                ),
            )
            if index < 79:
                self.add_profile(
                    index + 2,
                    expected_move_in_date=self.vacancy.availability_date
                    + timedelta(days=5),
                )
        self.db.commit()
        tenant_id = profile.tenant_id
        vacancy_id = self.vacancy.vacancy_id
        landlord_id = self.landlord.user_id

        statements: list[tuple[str, object]] = []

        def capture_statement(
            _connection,
            _cursor,
            statement: str,
            parameters,
            _context,
            _executemany,
        ) -> None:
            statements.append((statement, parameters))

        event.listen(self.engine, "before_cursor_execute", capture_statement)
        try:
            tenant_page = self.find_matches_for_tenant(
                tenant_id,
                limit=10,
            )
            tenant_query_count = len(statements)
            tenant_statements = statements.copy()
            statements.clear()
            landlord_page = self.service.find_for_landlord(
                vacancy_id,
                landlord_id,
                limit=10,
                offset=0,
                today=self.TODAY,
                now=self.NOW,
            )
            landlord_query_count = len(statements)
        finally:
            event.remove(
                self.engine,
                "before_cursor_execute",
                capture_statement,
            )

        with self.engine.connect() as connection:
            query_plans = [
                " ".join(
                    str(value)
                    for row in connection.exec_driver_sql(
                        f"EXPLAIN QUERY PLAN {statement}",
                        parameters,
                    )
                    for value in row
                )
                for statement, parameters in tenant_statements + statements
                if "FROM vacancies JOIN listings" in statement
                and "listing_moderation" in statement
            ]

        self.assertEqual(tenant_page.total, 81)
        self.assertEqual(len(tenant_page.items), 10)
        self.assertEqual(landlord_page.total, 80)
        self.assertEqual(len(landlord_page.items), 10)
        self.assertLessEqual(tenant_query_count, 12)
        self.assertLessEqual(landlord_query_count, 11)
        self.assertTrue(query_plans)
        self.assertTrue(
            all(
                "listing_moderation_latest_idx" in plan
                for plan in query_plans
            ),
            query_plans,
        )
        self.assertTrue(
            all(
                "vacancies_open_availability_listing_idx" in plan
                for plan in query_plans
            ),
            query_plans,
        )


if __name__ == "__main__":
    unittest.main()
