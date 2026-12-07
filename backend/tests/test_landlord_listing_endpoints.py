import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.landlord_listings import (
    get_landlord_dashboard_service,
    get_landlord_listing_service,
    get_landlord_performance_analytics_service,
    get_performance_analytics,
    landlord_dependency,
)
from app.api.v1.router import api_router
from app.db.session import get_db
from app.models.role import Role
from app.models.user import User
from app.schemas.landlord_dashboard import (
    LandlordBusinessDashboardResponse,
)
from app.schemas.landlord_performance_analytics import (
    LandlordPerformanceAnalyticsResponse,
)
from app.schemas.listing import LandlordListingResponse


class LandlordListingEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(api_router)
        self.service = Mock()
        self.dashboard_service = Mock()
        self.performance_analytics_service = Mock()
        self.landlord = User(user_id=8)
        self.app.dependency_overrides[get_landlord_listing_service] = (
            lambda: self.service
        )
        self.app.dependency_overrides[get_landlord_dashboard_service] = (
            lambda: self.dashboard_service
        )
        self.app.dependency_overrides[
            get_landlord_performance_analytics_service
        ] = lambda: self.performance_analytics_service
        self.app.dependency_overrides[landlord_dependency] = (
            lambda: self.landlord
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_listing(
        listing_id: int = 12,
        status: str = "draft",
    ) -> LandlordListingResponse:
        return LandlordListingResponse(
            listing_id=listing_id,
            area_id=3,
            title="A room",
            description="A room description",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="Test address",
            date_available=date(2026, 11, 1),
            status=status,
            created_at=datetime(2026, 10, 1),
            updated_at=datetime(2026, 10, 2),
            availability_status="available",
            photos=[],
        )

    def test_list_my_listings_uses_authenticated_landlord_id(self) -> None:
        self.service.list_for_landlord.return_value = [
            self.make_listing(),
        ]

        response = self.client.get("/api/v1/users/me/listings")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["listing_id"], 12)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.service.list_for_landlord.assert_called_once_with(8)

    def test_dashboard_uses_authenticated_landlord_id(self) -> None:
        self.dashboard_service.get_summary.return_value = (
            LandlordBusinessDashboardResponse(
                total_listings=2,
                available_rooms=1,
                occupied_rooms=1,
                reserved_rooms=0,
                total_enquiries=3,
                new_enquiries=1,
                active_conversations=2,
                listing_performance=[],
                monthly_enquiries=[],
            )
        )

        response = self.client.get("/api/v1/users/me/business-dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total_listings"], 2)
        self.dashboard_service.get_summary.assert_called_once_with(8)

    def test_performance_analytics_uses_authenticated_owner_and_filters(
        self,
    ) -> None:
        self.performance_analytics_service.report.return_value = (
            LandlordPerformanceAnalyticsResponse.model_validate(
                {
                    "as_of": "2026-03-31T12:00:00",
                    "reporting_period": {
                        "start_date": "2026-03-01",
                        "end_date": "2026-03-31",
                        "start_at": "2026-03-01T00:00:00",
                        "end_at_exclusive": "2026-04-01T00:00:00",
                        "grain": "monthly",
                    },
                    "scope": {
                        "scope": "listing",
                        "listing_id": 12,
                        "listing_title": "A room",
                        "property_address": None,
                        "scope_note": "Room listing scope.",
                    },
                    "metrics": {
                        "current_open_vacancies": 1,
                        "upcoming_vacancies": 0,
                        "filled_vacancies": 0,
                        "enquiries": 2,
                        "relevant_vacancies": 1,
                        "average_enquiries_per_vacancy": 2.0,
                        "completed_viewings": 1,
                        "viewing_conversion_rate": 0.5,
                        "average_time_to_fill_days": None,
                        "average_enquiry_response_hours": 1.0,
                        "active_interested_tenants": 1,
                        "unresolved_enquiries": 1,
                        "delayed_enquiry_responses": 0,
                    },
                    "vacancies": [],
                    "buckets": [],
                    "data_quality": {
                        "enquiries_without_vacancy_link": 0,
                        "enquiries_without_response_history": 0,
                        "fills_without_valid_open_history": 0,
                        "filled_vacancies_without_occupancy": 0,
                        "preference_limitation_available": False,
                        "preference_limitation_note": "Not inferred.",
                    },
                    "metric_definitions": {},
                    "insight_rules": {},
                },
            )
        )

        response = self.client.get(
            "/api/v1/users/me/performance-analytics",
            params={
                "start_date": "2026-03-01",
                "end_date": "2026-03-31",
                "grain": "monthly",
                "listing_id": 12,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["scope"]["listing_id"], 12)
        self.performance_analytics_service.report.assert_called_once_with(
            8,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "monthly",
            listing_id=12,
            property_listing_id=None,
        )

    def test_performance_analytics_forwards_property_filter(self) -> None:
        get_performance_analytics(
            response=Response(),
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 31),
            property_listing_id=12,
            current_landlord=self.landlord,
            service=self.performance_analytics_service,
        )

        self.performance_analytics_service.report.assert_called_once_with(
            8,
            date(2026, 3, 1),
            date(2026, 3, 31),
            "weekly",
            listing_id=None,
            property_listing_id=12,
        )

    def test_tenant_cannot_access_landlord_performance_analytics(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(
            user_id=9,
        )
        self.app.dependency_overrides[get_db] = lambda: Mock()
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="tenant"),
        ]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=role_repository,
        ):
            response = self.client.get(
                "/api/v1/users/me/performance-analytics",
                params={
                    "start_date": "2026-03-01",
                    "end_date": "2026-03-31",
                },
            )

        self.assertEqual(response.status_code, 403)
        self.performance_analytics_service.report.assert_not_called()

    def test_create_listing_uses_authenticated_landlord_id(self) -> None:
        self.service.create_listing.return_value = self.make_listing()

        response = self.client.post(
            "/api/v1/listings",
            json={
                "area_id": 3,
                "title": "A room",
                "description": "A room description",
                "room_type": "single_room",
                "monthly_rent": "4200.00",
                "deposit_amount": "4200.00",
                "address": "Test address",
                "date_available": "2026-11-01",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "draft")
        self.assertEqual(self.service.create_listing.call_args.args[0], 8)

    def test_create_listing_rejects_client_supplied_owner(self) -> None:
        response = self.client.post(
            "/api/v1/listings",
            json={
                "landlord_id": 99,
                "area_id": 3,
                "title": "A room",
                "description": "A room description",
                "room_type": "single_room",
                "monthly_rent": "4200.00",
                "deposit_amount": "4200.00",
                "address": "Test address",
                "date_available": "2026-11-01",
            },
        )

        self.assertEqual(response.status_code, 422)
        self.service.create_listing.assert_not_called()

    def test_update_listing_calls_service_with_authenticated_owner(self) -> None:
        self.service.update_listing.return_value = self.make_listing()

        response = self.client.patch(
            "/api/v1/listings/12",
            json={"title": "Updated room"},
        )

        self.assertEqual(response.status_code, 200)
        self.service.update_listing.assert_called_once()
        self.assertEqual(self.service.update_listing.call_args.args[:2], (8, 12))

    def test_submit_listing_calls_service_with_authenticated_owner(self) -> None:
        self.service.submit_listing.return_value = self.make_listing(
            status="pending",
        )

        response = self.client.post("/api/v1/listings/12/submit")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending")
        self.service.submit_listing.assert_called_once_with(8, 12)

    def test_withdraw_listing_calls_service_with_authenticated_owner(
        self,
    ) -> None:
        self.service.withdraw_listing.return_value = self.make_listing(
            status="closed",
        )

        response = self.client.post("/api/v1/listings/12/withdraw")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "closed")
        self.service.withdraw_listing.assert_called_once_with(8, 12)

    def test_availability_update_uses_authenticated_owner(self) -> None:
        self.service.update_availability.return_value = self.make_listing(
            status="active",
        ).model_copy(update={"availability_status": "occupied"})

        response = self.client.patch(
            "/api/v1/listings/12/availability",
            json={"availability_status": "occupied"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["availability_status"], "occupied")
        self.service.update_availability.assert_called_once_with(
            8,
            12,
            "occupied",
        )

    def test_availability_update_rejects_invalid_state(self) -> None:
        response = self.client.patch(
            "/api/v1/listings/12/availability",
            json={"availability_status": "pending"},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update_availability.assert_not_called()

    def test_upload_photo_passes_image_to_service(self) -> None:
        self.service.upload_photo.return_value = self.make_listing()

        response = self.client.post(
            "/api/v1/listings/12/photos",
            files={
                "photo": (
                    "room.png",
                    b"\x89PNG\r\n\x1a\nvalid-signature",
                    "image/png",
                ),
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.service.upload_photo.call_args.args[:2], (8, 12))

    def test_upload_photo_rejects_mismatched_file_signature(self) -> None:
        response = self.client.post(
            "/api/v1/listings/12/photos",
            files={"photo": ("room.png", b"not a PNG", "image/png")},
        )

        self.assertEqual(response.status_code, 415)
        self.service.upload_photo.assert_not_called()

    def test_upload_photo_rejects_unsupported_media_type(self) -> None:
        response = self.client.post(
            "/api/v1/listings/12/photos",
            files={"photo": ("room.gif", b"test image", "image/gif")},
        )

        self.assertEqual(response.status_code, 415)
        self.service.upload_photo.assert_not_called()

    def test_landlord_routes_reject_missing_authentication(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_db] = lambda: Mock()

        response = self.client.get("/api/v1/users/me/listings")

        self.assertEqual(response.status_code, 401)
        self.service.list_for_landlord.assert_not_called()

    def test_business_dashboard_rejects_missing_authentication(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_db] = lambda: Mock()

        response = self.client.get("/api/v1/users/me/business-dashboard")

        self.assertEqual(response.status_code, 401)
        self.dashboard_service.get_summary.assert_not_called()

    def test_tenant_cannot_use_landlord_listing_routes(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(
            user_id=9,
        )
        self.app.dependency_overrides[get_db] = lambda: Mock()
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="tenant"),
        ]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=role_repository,
        ):
            response = self.client.get("/api/v1/users/me/listings")

        self.assertEqual(response.status_code, 403)
        self.service.list_for_landlord.assert_not_called()

    def test_tenant_cannot_update_listing_availability(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(
            user_id=9,
        )
        self.app.dependency_overrides[get_db] = lambda: Mock()
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="tenant"),
        ]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=role_repository,
        ):
            response = self.client.patch(
                "/api/v1/listings/12/availability",
                json={"availability_status": "occupied"},
            )

        self.assertEqual(response.status_code, 403)
        self.service.update_availability.assert_not_called()


if __name__ == "__main__":
    unittest.main()
