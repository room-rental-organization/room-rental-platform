import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.tenant_rental_profiles import (
    get_tenant_rental_profile_service,
    tenant_dependency,
)
from app.api.v1.router import api_router
from app.db.session import get_db
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.area import AreaResponse
from app.schemas.tenant_rental_profile import (
    ReadyToMoveStatusResponse,
    TenantRentalProfileCompleteness,
    TenantRentalProfileResponse,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileIncompleteError,
)


class TenantRentalProfileEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(api_router)
        self.service = Mock()
        self.tenant = User(user_id=6)
        self.app.dependency_overrides[get_tenant_rental_profile_service] = (
            lambda: self.service
        )
        self.app.dependency_overrides[tenant_dependency] = lambda: self.tenant
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_profile() -> TenantRentalProfileResponse:
        now = datetime.now(timezone.utc)
        return TenantRentalProfileResponse(
            profile_id=4,
            minimum_budget=Decimal("1000.00"),
            maximum_budget=Decimal("5000.00"),
            preferred_room_type="single_room",
            expected_move_in_date=date.today() + timedelta(days=14),
            expected_duration_months=12,
            preferred_locations=[
                AreaResponse(area_id=3, name="Rosebank"),
            ],
            required_amenities=["Parking"],
            participation_status="inactive",
            consent_version=None,
            consented_at=None,
            completeness=TenantRentalProfileCompleteness(
                percentage=100,
                is_complete=True,
                missing_fields=[],
            ),
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def make_status() -> ReadyToMoveStatusResponse:
        return ReadyToMoveStatusResponse(
            participation_status="active",
            consent_version="v1",
            consented_at=datetime.now(timezone.utc),
            current_consent_version="v1",
            consent_is_current=True,
        )

    def test_create_profile_uses_authenticated_tenant(self) -> None:
        self.service.create_for_tenant.return_value = (
            self.make_profile(),
            True,
        )

        response = self.client.post("/api/v1/users/me/rental-profile")

        self.assertEqual(response.status_code, 201)
        self.service.create_for_tenant.assert_called_once_with(6)
        self.assertNotIn("tenant_id", response.json())
        self.assertNotIn("email", response.json())
        self.assertNotIn("phone_no", response.json())

    def test_create_profile_returns_ok_when_profile_already_exists(self) -> None:
        self.service.create_for_tenant.return_value = (
            self.make_profile(),
            False,
        )

        response = self.client.post("/api/v1/users/me/rental-profile")

        self.assertEqual(response.status_code, 200)

    def test_tenant_cannot_set_verification_status_in_profile_update(self) -> None:
        response = self.client.patch(
            "/api/v1/users/me/rental-profile",
            json={"identity_status": "verified"},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update_for_tenant.assert_not_called()

    def test_get_profile_returns_completeness_and_safe_fields(self) -> None:
        self.service.get_for_tenant.return_value = self.make_profile()

        response = self.client.get("/api/v1/users/me/rental-profile")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["completeness"]["percentage"], 100)
        self.assertEqual(
            response.json()["preferred_locations"],
            [{"area_id": 3, "name": "Rosebank"}],
        )
        self.assertNotIn("tenant_id", response.json())
        self.assertNotIn("email", response.json())
        self.service.get_for_tenant.assert_called_once_with(6)

    def test_patch_updates_only_authenticated_tenants_profile(self) -> None:
        self.service.update_preferences.return_value = self.make_profile()

        response = self.client.patch(
            "/api/v1/users/me/rental-profile",
            json={"maximum_budget": "6500.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.service.update_preferences.assert_called_once()
        self.assertEqual(
            self.service.update_preferences.call_args.args[0],
            self.tenant.user_id,
        )

    def test_update_rejects_bad_budget_range_and_past_move_in_date(self) -> None:
        inverted_range = self.client.patch(
            "/api/v1/users/me/rental-profile",
            json={"minimum_budget": "6000", "maximum_budget": "5000"},
        )
        past_date = self.client.patch(
            "/api/v1/users/me/rental-profile",
            json={"expected_move_in_date": "2020-01-01"},
        )

        self.assertEqual(inverted_range.status_code, 422)
        self.assertEqual(past_date.status_code, 422)
        self.service.update_preferences.assert_not_called()

    def test_incomplete_profile_cannot_activate(self) -> None:
        self.service.activate.side_effect = TenantRentalProfileIncompleteError(
            ["preferred_locations", "maximum_budget"],
        )

        response = self.client.post(
            "/api/v1/users/me/ready-to-move/activate",
            json={"consent_accepted": True, "consent_version": "v1"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"]["code"],
            "profile_incomplete",
        )
        self.assertEqual(
            set(response.json()["detail"]["missing_fields"]),
            {"preferred_locations", "maximum_budget"},
        )

    def test_status_and_pause_actions_use_authenticated_tenant(self) -> None:
        self.service.get_participation_status.return_value = self.make_status()
        self.service.pause.return_value = self.make_status()

        status_response = self.client.get("/api/v1/users/me/ready-to-move")
        pause_response = self.client.post(
            "/api/v1/users/me/ready-to-move/pause",
        )

        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(pause_response.status_code, 200)
        self.service.get_participation_status.assert_called_once_with(6)
        self.service.pause.assert_called_once_with(6)

    def test_profile_routes_reject_missing_authentication(self) -> None:
        self.app.dependency_overrides.pop(tenant_dependency)

        response = self.client.get("/api/v1/users/me/rental-profile")

        self.assertEqual(response.status_code, 401)
        self.service.get_for_tenant.assert_not_called()

    def test_landlord_cannot_access_tenant_profile_routes(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        User.__table__.create(engine)
        Role.__table__.create(engine)
        UserRole.__table__.create(engine)
        session = Session(engine)
        landlord = User(
            user_id=8,
            full_name="Landlord",
            phone_no="+27123456789",
            email="landlord@example.com",
        )
        landlord_role = Role(role_id=2, name="landlord")
        session.add_all(
            [
                landlord,
                landlord_role,
                UserRole(user_id=8, role_id=2),
            ],
        )
        session.commit()
        self.app.dependency_overrides.pop(tenant_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: landlord
        self.app.dependency_overrides[get_db] = lambda: session

        response = self.client.get("/api/v1/users/me/rental-profile")

        self.assertEqual(response.status_code, 403)
        self.service.get_for_tenant.assert_not_called()
        session.close()
        engine.dispose()

    def test_other_tenant_ids_are_not_accepted_in_update_payload(self) -> None:
        response = self.client.patch(
            "/api/v1/users/me/rental-profile",
            json={"tenant_id": 99, "maximum_budget": "6000"},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update_preferences.assert_not_called()


if __name__ == "__main__":
    unittest.main()
