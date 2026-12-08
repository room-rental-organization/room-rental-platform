import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.vacancies import (
    admin_vacancy_manage_dependency,
    admin_vacancy_read_dependency,
    get_admin_operations_service,
    get_vacancy_matching_service,
    get_vacancy_service,
    landlord_dependency,
    tenant_dependency,
)
from app.api.v1.router import api_router
from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.role import Role
from app.models.user import User
from app.schemas.vacancy import (
    OccupancyResponse,
    VacancyCompletionResponse,
    VacancyLifecycleEventResponse,
    VacancyResponse,
    VacancySummaryResponse,
)
from app.schemas.admin_operations import AdminVacancyResponse
from app.schemas.vacancy_matching import (
    TenantVacancyMatch,
    TenantVacancyMatchPage,
    VacancyMatch,
    VacancyMatchCriterion,
    VacancyMatchPage,
    VacancyMatchProfile,
)
from app.schemas.trust_verification import (
    PublicListingTrustIndicators,
    PublicTenantTrustIndicators,
)
from app.services.vacancy_matching_service import (
    VacancyMatchingForbiddenError,
    VacancyMatchingNotFoundError,
    VacancyMatchingUnavailableError,
)


class VacancyEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(api_router)
        self.service = Mock()
        self.admin_operations_service = Mock()
        self.matching_service = Mock()
        self.landlord = User(user_id=8)
        self.admin = User(user_id=1)
        self.tenant = User(user_id=6)
        self.app.dependency_overrides[get_vacancy_service] = lambda: self.service
        self.app.dependency_overrides[get_admin_operations_service] = (
            lambda: self.admin_operations_service
        )
        self.app.dependency_overrides[get_vacancy_matching_service] = (
            lambda: self.matching_service
        )
        self.app.dependency_overrides[landlord_dependency] = lambda: self.landlord
        self.app.dependency_overrides[admin_vacancy_read_dependency] = (
            lambda: self.admin
        )
        self.app.dependency_overrides[admin_vacancy_manage_dependency] = (
            lambda: self.admin
        )
        self.app.dependency_overrides[tenant_dependency] = lambda: self.tenant
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_vacancy(
        vacancy_id: int = 21,
        status: str = "upcoming",
    ) -> VacancyResponse:
        return VacancyResponse(
            vacancy_id=vacancy_id,
            listing_id=12,
            availability_date=date(2026, 12, 15),
            monthly_rent=Decimal("4500.00"),
            status=status,
            expires_at=None,
            completed_at=None,
            created_at=datetime(2026, 12, 1),
            updated_at=datetime(2026, 12, 1),
        )

    def test_create_uses_authenticated_landlord_and_room_id(self) -> None:
        self.service.create.return_value = self.make_vacancy()

        response = self.client.post(
            "/api/v1/listings/12/vacancies",
            json={
                "availability_date": "2026-12-15",
                "monthly_rent": "4500.00",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "upcoming")
        self.service.create.assert_called_once()
        self.assertEqual(
            self.service.create.call_args.args[:2],
            (12, 8),
        )

    def test_list_retrieves_authenticated_landlord_vacancies(self) -> None:
        self.service.list_for_landlord.return_value = [self.make_vacancy()]

        response = self.client.get("/api/v1/users/me/vacancies")

        self.assertEqual(response.status_code, 200)
        self.service.list_for_landlord.assert_called_once_with(8)

    def test_summary_retrieves_authenticated_landlord_summary(self) -> None:
        self.service.summary_for_landlord.return_value = (
            VacancySummaryResponse(
                total_vacancies=1,
                upcoming=1,
                open=0,
                paused=0,
                filled=0,
                cancelled=0,
                expired=0,
            )
        )

        response = self.client.get("/api/v1/users/me/vacancies/summary")

        self.assertEqual(response.status_code, 200)
        self.service.summary_for_landlord.assert_called_once_with(8)

    def test_vacancy_matches_are_scoped_and_paginated(self) -> None:
        self.matching_service.find_for_landlord.return_value = VacancyMatchPage(
            items=[],
            total=0,
            limit=10,
            offset=5,
            has_more=False,
        )

        response = self.client.get(
            "/api/v1/users/me/vacancies/21/matches"
            "?limit=10&offset=5&minimum_score=60.25",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.matching_service.find_for_landlord.assert_called_once_with(
            21,
            8,
            limit=10,
            offset=5,
            minimum_score=Decimal("60.25"),
        )

    def test_vacancy_matches_enforce_ownership(self) -> None:
        self.matching_service.find_for_landlord.side_effect = (
            VacancyMatchingForbiddenError("Not the listing landlord.")
        )

        response = self.client.get(
            "/api/v1/users/me/vacancies/21/matches",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Vacancy not found."})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_vacancy_matches_require_landlord_role(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = (
            lambda: User(user_id=99)
        )
        self.app.dependency_overrides[get_db] = lambda: None
        roles = Mock()
        roles.list_for_user.return_value = [Role(role_id=3, name="tenant")]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=roles,
        ):
            response = self.client.get(
                "/api/v1/users/me/vacancies/21/matches",
            )

        self.assertEqual(response.status_code, 403)
        self.matching_service.find_for_landlord.assert_not_called()

    def test_vacancy_matches_reject_out_of_range_limit(self) -> None:
        response = self.client.get(
            "/api/v1/users/me/vacancies/21/matches?limit=51",
        )

        self.assertEqual(response.status_code, 422)
        self.matching_service.find_for_landlord.assert_not_called()

    def test_tenant_matches_are_scoped_to_authenticated_tenant(self) -> None:
        self.matching_service.find_for_tenant.return_value = (
            TenantVacancyMatchPage(
                items=[],
                total=0,
                limit=20,
                offset=0,
                has_more=False,
            )
        )

        response = self.client.get(
            "/api/v1/users/me/rental-profile/matches"
            "?limit=10&offset=2&minimum_score=70.50&area_id=3"
            "&maximum_rent=5000.00&room_type=single_room"
            "&tenant_id=999&compatibility_score=100",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.matching_service.find_for_tenant.assert_called_once_with(
            self.tenant.user_id,
            limit=10,
            offset=2,
            minimum_score=Decimal("70.50"),
            area_id=3,
            maximum_rent=Decimal("5000.00"),
            room_type="single_room",
        )

    def test_tenant_matches_reject_out_of_range_limit(self) -> None:
        response = self.client.get(
            "/api/v1/users/me/rental-profile/matches?limit=51",
        )

        self.assertEqual(response.status_code, 422)
        self.matching_service.find_for_tenant.assert_not_called()

    def test_match_filters_reject_invalid_values(self) -> None:
        invalid_requests = (
            "/api/v1/users/me/vacancies/21/matches?minimum_score=101",
            "/api/v1/users/me/rental-profile/matches?minimum_score=-1",
            "/api/v1/users/me/rental-profile/matches?area_id=0",
            "/api/v1/users/me/rental-profile/matches?maximum_rent=0",
            "/api/v1/users/me/rental-profile/matches?room_type=tent",
        )

        for path in invalid_requests:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 422)

        self.matching_service.find_for_landlord.assert_not_called()
        self.matching_service.find_for_tenant.assert_not_called()

    def test_landlord_match_response_excludes_tenant_identity_and_contacts(
        self,
    ) -> None:
        criterion = VacancyMatchCriterion(
            criterion="location",
            points_awarded=Decimal("35.00"),
            maximum_points=35,
            explanation="Location matches the preferred area.",
        )
        self.matching_service.find_for_landlord.return_value = VacancyMatchPage(
            items=[
                VacancyMatch(
                    compatibility_score=Decimal("95.00"),
                    profile=VacancyMatchProfile(
                        preferred_locations=["Rosebank"],
                        minimum_budget=Decimal("1000.00"),
                        maximum_budget=Decimal("5000.00"),
                        preferred_room_type="single_room",
                        expected_move_in_date=date(2026, 12, 15),
                        expected_duration_months=12,
                        required_amenities=[],
                    ),
                    tenant_trust=PublicTenantTrustIndicators(
                        phone_status="verified",
                        phone_confirmed_at=datetime(2026, 11, 1),
                        identity_status="expired",
                        identity_confirmed_at=datetime(2025, 1, 1),
                    ),
                    eligibility_explanations=["Profile is eligible."],
                    criteria=[criterion],
                ),
            ],
            total=1,
            limit=20,
            offset=0,
            has_more=False,
        )

        response = self.client.get(
            "/api/v1/users/me/vacancies/21/matches",
        )

        self.assertEqual(response.status_code, 200)
        match = response.json()["items"][0]
        self.assertEqual(match["compatibility_score"], "95.00")
        self.assertEqual(match["tenant_trust"]["phone_status"], "verified")
        self.assertEqual(match["tenant_trust"]["identity_status"], "expired")
        self.assertEqual(match["criteria"][0]["explanation"], criterion.explanation)
        self.assertNotIn("profile_id", match["profile"])
        self.assertNotIn("tenant_id", match["profile"])
        self.assertNotIn("email", match)
        self.assertNotIn("phone_no", match)

    def test_tenant_match_response_contains_only_public_vacancy_details(
        self,
    ) -> None:
        criterion = VacancyMatchCriterion(
            criterion="budget",
            points_awarded=Decimal("30.00"),
            maximum_points=30,
            explanation="Rent is within budget.",
        )
        self.matching_service.find_for_tenant.return_value = (
            TenantVacancyMatchPage(
                items=[
                    TenantVacancyMatch(
                        match_exposure_id=801,
                        vacancy_id=21,
                        listing_id=12,
                        room_title="Garden room",
                        area_name="Rosebank",
                        monthly_rent=Decimal("4500.00"),
                        availability_date=date(2026, 12, 15),
                        room_type="single_room",
                        vacancy_status="open",
                        listing_updated_at=datetime(2026, 12, 1),
                        vacancy_updated_at=datetime(2026, 12, 1),
                        landlord_trust=PublicListingTrustIndicators(
                            phone_verified=False,
                            phone_status="unverified",
                            phone_confirmed_at=None,
                            identity_status="under_review",
                            property_authorization_status="expired",
                            identity_confirmed_at=None,
                            property_authorization_confirmed_at=datetime(
                                2025,
                                1,
                                1,
                            ),
                            listing_moderation_status="approved",
                            listing_moderated_at=datetime(2026, 11, 1),
                            listing_updated_at=datetime(2026, 12, 1),
                        ),
                        compatibility_score=Decimal("95.00"),
                        criteria=[criterion],
                        eligibility_explanations=["Vacancy is eligible."],
                    ),
                ],
                total=1,
                limit=20,
                offset=0,
                has_more=False,
            )
        )

        response = self.client.get(
            "/api/v1/users/me/rental-profile/matches",
        )

        self.assertEqual(response.status_code, 200)
        match = response.json()["items"][0]
        self.assertEqual(match["criteria"][0]["criterion"], "budget")
        self.assertEqual(match["vacancy_status"], "open")
        self.assertEqual(
            match["landlord_trust"]["listing_moderation_status"],
            "approved",
        )
        self.assertNotIn("address", match)
        self.assertNotIn("landlord_id", match)
        self.assertNotIn("phone_no", match)

    def test_tenant_matches_require_tenant_role(self) -> None:
        self.app.dependency_overrides.pop(tenant_dependency)
        self.app.dependency_overrides[get_current_user] = (
            lambda: User(user_id=99)
        )
        self.app.dependency_overrides[get_db] = lambda: None
        roles = Mock()
        roles.list_for_user.return_value = [Role(role_id=2, name="landlord")]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=roles,
        ):
            response = self.client.get(
                "/api/v1/users/me/rental-profile/matches",
            )

        self.assertEqual(response.status_code, 403)
        self.matching_service.find_for_tenant.assert_not_called()

    def test_tenant_matches_report_missing_or_ineligible_profile(self) -> None:
        self.matching_service.find_for_tenant.side_effect = (
            VacancyMatchingNotFoundError("Tenant rental profile not found.")
        )
        missing = self.client.get(
            "/api/v1/users/me/rental-profile/matches",
        )
        self.matching_service.find_for_tenant.side_effect = (
            VacancyMatchingUnavailableError(
                "Current Ready-to-Move consent is required.",
            )
        )
        ineligible = self.client.get(
            "/api/v1/users/me/rental-profile/matches",
        )

        self.assertEqual(missing.status_code, 404)
        self.assertEqual(ineligible.status_code, 409)

    def test_landlord_can_retrieve_authorized_vacancy_event_history(self) -> None:
        self.service.event_history.return_value = [
            VacancyLifecycleEventResponse(
                event_id=91,
                vacancy_id=21,
                event_type="opened",
                previous_status="upcoming",
                new_status="open",
                actor_type="user",
                actor_user_id=8,
                actor_name="Landlord",
                occurred_at=datetime(2026, 12, 1, 8),
                event_metadata=None,
            ),
        ]

        response = self.client.get(
            "/api/v1/users/me/vacancies/21/events",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["event_type"], "opened")
        self.assertEqual(response.json()[0]["actor_name"], "Landlord")
        self.service.event_history.assert_called_once_with(21, 8)

    def test_lifecycle_endpoints_use_authenticated_landlord(self) -> None:
        self.service.open.return_value = self.make_vacancy(status="open")
        self.service.pause.return_value = self.make_vacancy(status="paused")
        self.service.resume.return_value = self.make_vacancy(status="open")
        self.service.cancel.return_value = self.make_vacancy(status="cancelled")

        open_response = self.client.post("/api/v1/users/me/vacancies/21/open")
        pause_response = self.client.post("/api/v1/users/me/vacancies/21/pause")
        resume_response = self.client.post(
            "/api/v1/users/me/vacancies/21/resume",
        )
        cancel_response = self.client.post(
            "/api/v1/users/me/vacancies/21/cancel",
        )

        self.assertEqual(open_response.status_code, 200)
        self.assertEqual(pause_response.status_code, 200)
        self.assertEqual(resume_response.status_code, 200)
        self.assertEqual(cancel_response.status_code, 200)

    def test_update_rejects_extra_fields(self) -> None:
        response = self.client.patch(
            "/api/v1/users/me/vacancies/21",
            json={"status": "open"},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update.assert_not_called()

    def test_create_then_open_uses_room_and_vacancy_ids(self) -> None:
        created = self.make_vacancy(status="upcoming")
        opened = self.make_vacancy(status="open")
        self.service.create.return_value = created
        self.service.open.return_value = opened

        create_response = self.client.post(
            "/api/v1/listings/12/vacancies",
            json={
                "availability_date": "2026-12-15",
                "monthly_rent": "4500.00",
            },
        )
        open_response = self.client.post(
            "/api/v1/users/me/vacancies/21/open",
        )

        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(open_response.status_code, 200)
        self.assertEqual(open_response.json()["status"], "open")
        self.service.create.assert_called_once()
        self.service.open.assert_called_once_with(21, 8)

    def test_duplicate_active_vacancy_maps_to_conflict(self) -> None:
        from app.services.vacancy_service import VacancyConflictError

        self.service.create.side_effect = VacancyConflictError(
            "The room already has an active vacancy.",
        )

        response = self.client.post(
            "/api/v1/listings/12/vacancies",
            json={
                "availability_date": "2026-12-15",
                "monthly_rent": "4500.00",
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("already has an active vacancy", response.json()["detail"])

    def test_fill_endpoint_uses_authenticated_landlord_and_completion_data(
        self,
    ) -> None:
        self.service.complete.return_value = VacancyCompletionResponse(
            vacancy=self.make_vacancy(status="filled").model_copy(
                update={"completed_at": datetime(2026, 12, 5)},
            ),
            occupancy=OccupancyResponse(
                occupancy_id=31,
                vacancy_id=21,
                listing_id=12,
                tenant_id=7,
                move_in_date=date(2026, 12, 5),
                move_out_date=None,
                monthly_rent=Decimal("4500.00"),
                created_at=datetime(2026, 12, 5),
                updated_at=datetime(2026, 12, 5),
            ),
            closed_enquiry_count=2,
            unsuccessful_lead_count=1,
            unlinked_enquiry_count=1,
        )

        response = self.client.post(
            "/api/v1/users/me/vacancies/21/fill",
            json={
                "tenant_id": 7,
                "move_in_date": "2026-12-15",
                "lead_id": 45,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["vacancy"]["status"], "filled")
        self.assertEqual(response.json()["occupancy"]["tenant_id"], 7)
        self.assertEqual(response.json()["unlinked_enquiry_count"], 1)
        self.assertEqual(self.service.complete.call_args.args[:2], (21, 8))
        self.assertEqual(
            self.service.complete.call_args.args[2].tenant_id,
            7,
        )
        self.assertEqual(
            self.service.complete.call_args.args[2].lead_id,
            45,
        )

    def test_fill_endpoint_rejects_missing_completion_details(self) -> None:
        response = self.client.post(
            "/api/v1/users/me/vacancies/21/fill",
            json={"tenant_id": 7},
        )

        self.assertEqual(response.status_code, 422)
        self.service.complete.assert_not_called()

    def test_admin_can_list_all_vacancies(self) -> None:
        self.admin_operations_service.list_vacancies.return_value = [
            AdminVacancyResponse(
                vacancy_id=21,
                listing_id=12,
                listing_title="Room",
                listing_address="1 Main Road",
                landlord_user_id=8,
                landlord_name="Landlord",
                availability_date=date(2026, 12, 15),
                monthly_rent=Decimal("4500.00"),
                status="upcoming",
                expires_at=None,
                completed_at=None,
                created_at=datetime(2026, 12, 1),
                updated_at=datetime(2026, 12, 1),
            ),
        ]

        response = self.client.get("/api/v1/admin/vacancies")

        self.assertEqual(response.status_code, 200)
        self.admin_operations_service.list_vacancies.assert_called_once_with(
            query=None,
            vacancy_status=None,
            limit=50,
            offset=0,
        )

    def test_admin_can_retrieve_vacancy_event_history(self) -> None:
        self.service.event_history.return_value = []

        response = self.client.get("/api/v1/admin/vacancies/21/events")

        self.assertEqual(response.status_code, 200)
        self.service.event_history.assert_called_once_with(
            21,
            1,
            is_admin=True,
        )


if __name__ == "__main__":
    unittest.main()
