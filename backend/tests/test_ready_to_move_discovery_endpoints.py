import unittest
from datetime import date, timedelta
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
    landlord_dependency,
    tenant_dependency,
)
from app.api.v1.router import api_router
from app.db.session import get_db
from app.models.amenity import Amenity
from app.models.area import Area
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.role import Role
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_amenities,
    tenant_rental_profile_locations,
)
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.tenant_rental_profile import (
    ReadyToMoveDiscoveryPage,
    ReadyToMoveDiscoveryProfile,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)


class ReadyToMoveDiscoveryEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(api_router)
        self.service = Mock()
        self.landlord = User(user_id=8)
        self.app.dependency_overrides[get_tenant_rental_profile_service] = (
            lambda: self.service
        )
        self.app.dependency_overrides[landlord_dependency] = (
            lambda: self.landlord
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_page(
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> ReadyToMoveDiscoveryPage:
        return ReadyToMoveDiscoveryPage(
            items=[
                ReadyToMoveDiscoveryProfile(
                    preferred_locations=["Rosebank"],
                    minimum_budget=Decimal("3000.00"),
                    maximum_budget=Decimal("6000.00"),
                    preferred_room_type="single_room",
                    expected_move_in_date=date(2026, 12, 15),
                    expected_duration_months=12,
                    required_amenities=["Parking"],
                ),
            ],
            total=1,
            limit=limit,
            offset=offset,
            has_more=False,
        )

    def test_landlord_receives_only_approved_profile_fields(self) -> None:
        self.service.discover_eligible_profiles.return_value = self.make_page(
            limit=10,
            offset=5,
        )

        response = self.client.get(
            "/api/v1/users/me/ready-to-move/discovery",
            params={"limit": 10, "offset": 5},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            set(payload["items"][0]),
            {
                "preferred_locations",
                "minimum_budget",
                "maximum_budget",
                "preferred_room_type",
                "expected_move_in_date",
                "expected_duration_months",
                "required_amenities",
            },
        )
        for forbidden_field in (
            "tenant_id",
            "profile_id",
            "email",
            "phone_no",
            "identity_number",
            "identity_document",
            "moderation_status",
            "security_flags",
        ):
            self.assertNotIn(forbidden_field, str(payload).lower())
        self.service.discover_eligible_profiles.assert_called_once_with(
            limit=10,
            offset=5,
        )

    def test_identity_parameters_cannot_select_another_tenant(self) -> None:
        self.service.discover_eligible_profiles.return_value = self.make_page()

        response = self.client.get(
            "/api/v1/users/me/ready-to-move/discovery",
            params={
                "tenant_id": 777,
                "profile_id": 998,
                "landlord_id": 445,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["items"]), 1)
        self.service.discover_eligible_profiles.assert_called_once_with(
            limit=20,
            offset=0,
        )

    def test_pagination_parameters_are_bounded(self) -> None:
        for params in (
            {"limit": 0},
            {"limit": 51},
            {"offset": 100_001},
        ):
            response = self.client.get(
                "/api/v1/users/me/ready-to-move/discovery",
                params=params,
            )
            self.assertEqual(response.status_code, 422)

        self.service.discover_eligible_profiles.assert_not_called()

    def test_missing_authentication_is_rejected(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_db] = lambda: None

        response = self.client.get(
            "/api/v1/users/me/ready-to-move/discovery",
        )

        self.assertEqual(response.status_code, 401)
        self.service.discover_eligible_profiles.assert_not_called()

    def test_tenant_role_is_forbidden_from_discovery(self) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        User.__table__.create(engine)
        Role.__table__.create(engine)
        UserRole.__table__.create(engine)
        session = Session(engine)
        tenant = User(
            user_id=9,
            full_name="Tenant",
            phone_no="+27123456789",
            email="tenant@example.com",
        )
        tenant_role = Role(role_id=1, name="tenant")
        session.add_all(
            [
                tenant,
                tenant_role,
                UserRole(user_id=9, role_id=1),
            ],
        )
        session.commit()
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: tenant
        self.app.dependency_overrides[get_db] = lambda: session

        try:
            response = self.client.get(
                "/api/v1/users/me/ready-to-move/discovery",
            )
        finally:
            session.close()
            engine.dispose()

        self.assertEqual(response.status_code, 403)
        self.service.discover_eligible_profiles.assert_not_called()

    def test_complete_tenant_journey_and_non_opted_in_tenant_visibility(
        self,
    ) -> None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        User.__table__.create(engine)
        Area.__table__.create(engine)
        Amenity.__table__.create(engine)
        TenantRentalProfile.__table__.create(engine)
        NotificationOutboxEvent.__table__.create(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE rental_interest_notifications ("
                "tenant_profile_id INTEGER, event_type VARCHAR(32), "
                "status VARCHAR(12), in_app_visible BOOLEAN, "
                "whatsapp_delivery_status VARCHAR(12), "
                "whatsapp_next_attempt_at DATETIME)",
            )
        tenant_rental_profile_locations.create(engine)
        tenant_rental_profile_amenities.create(engine)
        session = Session(engine, expire_on_commit=False)

        tenant = User(
            user_id=20,
            full_name="Pool Tenant",
            phone_no="+27123456780",
            email="pool-tenant@example.com",
        )
        legacy_tenant = User(
            user_id=21,
            full_name="Existing Tenant",
            phone_no="+27123456781",
            email="existing-tenant@example.com",
        )
        landlord = User(
            user_id=22,
            full_name="Pool Landlord",
            phone_no="+27123456782",
            email="pool-landlord@example.com",
        )
        session.add_all(
            [
                tenant,
                legacy_tenant,
                landlord,
                Area(area_id=3, name="Rosebank"),
                Amenity(amenity_id=5, name="Parking"),
            ],
        )
        session.commit()
        self.app.dependency_overrides[get_tenant_rental_profile_service] = (
            lambda: TenantRentalProfileService(session)
        )
        self.app.dependency_overrides[tenant_dependency] = lambda: tenant
        self.app.dependency_overrides[landlord_dependency] = lambda: landlord

        try:
            created = self.client.post("/api/v1/users/me/rental-profile")
            duplicate_create = self.client.post(
                "/api/v1/users/me/rental-profile",
            )
            legacy_profile = TenantRentalProfileService(
                session,
            ).create_for_tenant(legacy_tenant.user_id)[0]

            self.assertEqual(created.status_code, 201)
            self.assertEqual(duplicate_create.status_code, 200)
            profile_id = created.json()["profile_id"]
            self.assertEqual(duplicate_create.json()["profile_id"], profile_id)
            self.assertEqual(
                legacy_profile.participation_status,
                "inactive",
            )

            initial_profile = self.client.get(
                "/api/v1/users/me/rental-profile",
            )
            self.assertEqual(initial_profile.json()["completeness"]["percentage"], 0)
            incomplete_activation = self.client.post(
                "/api/v1/users/me/ready-to-move/activate",
                json={
                    "consent_accepted": True,
                    "consent_version": "v1",
                },
            )
            self.assertEqual(incomplete_activation.status_code, 409)
            self.assertEqual(
                incomplete_activation.json()["detail"]["code"],
                "profile_incomplete",
            )
            inactive_status = self.client.get(
                "/api/v1/users/me/ready-to-move",
            )
            self.assertEqual(
                inactive_status.json()["participation_status"],
                "inactive",
            )
            self.assertIsNone(inactive_status.json()["consented_at"])

            updated_profile = self.client.patch(
                "/api/v1/users/me/rental-profile",
                json={
                    "minimum_budget": "3000.00",
                    "maximum_budget": "6000.00",
                    "preferred_room_type": "single_room",
                    "expected_move_in_date": (
                        date.today() + timedelta(days=14)
                    ).isoformat(),
                    "expected_duration_months": 12,
                    "preferred_area_ids": [3],
                    "required_amenities": ["Parking"],
                },
            )
            self.assertEqual(updated_profile.status_code, 200)
            self.assertEqual(
                updated_profile.json()["completeness"]["percentage"],
                100,
            )

            activated = self.client.post(
                "/api/v1/users/me/ready-to-move/activate",
                json={
                    "consent_accepted": True,
                    "consent_version": "v1",
                },
            )
            self.assertEqual(activated.status_code, 200)
            self.assertEqual(
                activated.json()["participation_status"],
                "active",
            )
            self.assertTrue(activated.json()["consent_is_current"])
            self.assertIsNotNone(activated.json()["consented_at"])

            discovery_path = "/api/v1/users/me/ready-to-move/discovery"
            active_discovery = self.client.get(discovery_path)
            self.assertEqual(active_discovery.status_code, 200)
            active_payload = active_discovery.json()
            self.assertEqual(active_payload["total"], 1)
            self.assertEqual(
                active_payload["items"][0]["preferred_locations"],
                ["Rosebank"],
            )
            self.assertEqual(
                active_payload["items"][0]["required_amenities"],
                ["Parking"],
            )
            self.assertEqual(
                set(active_payload["items"][0]),
                {
                    "preferred_locations",
                    "minimum_budget",
                    "maximum_budget",
                    "preferred_room_type",
                    "expected_move_in_date",
                    "expected_duration_months",
                    "required_amenities",
                },
            )

            paused = self.client.post(
                "/api/v1/users/me/ready-to-move/pause",
            )
            self.assertEqual(paused.json()["participation_status"], "paused")
            self.assertEqual(self.client.get(discovery_path).json()["total"], 0)

            reactivated = self.client.post(
                "/api/v1/users/me/ready-to-move/reactivate",
            )
            self.assertEqual(
                reactivated.json()["participation_status"],
                "active",
            )
            self.assertTrue(reactivated.json()["consent_is_current"])
            self.assertEqual(self.client.get(discovery_path).json()["total"], 1)

            withdrawn = self.client.post(
                "/api/v1/users/me/ready-to-move/withdraw",
            )
            self.assertEqual(
                withdrawn.json()["participation_status"],
                "inactive",
            )
            self.assertEqual(self.client.get(discovery_path).json()["total"], 0)

            self.app.dependency_overrides[tenant_dependency] = (
                lambda: legacy_tenant
            )
            other_tenant_profile = self.client.get(
                "/api/v1/users/me/rental-profile",
                params={"tenant_id": tenant.user_id},
            )
            self.assertEqual(other_tenant_profile.status_code, 200)
            self.assertEqual(
                other_tenant_profile.json()["profile_id"],
                legacy_profile.profile_id,
            )
            self.assertNotEqual(
                other_tenant_profile.json()["profile_id"],
                profile_id,
            )
            attempted_cross_tenant_update = self.client.patch(
                "/api/v1/users/me/rental-profile",
                json={
                    "tenant_id": tenant.user_id,
                    "maximum_budget": "7000.00",
                },
            )
            self.assertEqual(attempted_cross_tenant_update.status_code, 422)

            self.app.dependency_overrides[tenant_dependency] = lambda: tenant
            preserved_profile = self.client.get(
                "/api/v1/users/me/rental-profile",
            )
            self.assertEqual(
                preserved_profile.json()["participation_status"],
                "inactive",
            )
            self.assertEqual(
                preserved_profile.json()["preferred_locations"][0]["name"],
                "Rosebank",
            )
            self.assertEqual(
                preserved_profile.json()["maximum_budget"],
                "6000.00",
            )
        finally:
            session.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
