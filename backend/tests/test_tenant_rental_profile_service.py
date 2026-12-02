import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.amenity import Amenity
from app.models.area import Area
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_amenities,
    tenant_rental_profile_locations,
)
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.user import User
from app.schemas.tenant_rental_profile import (
    ReadyToMoveActivationRequest,
    TenantRentalProfileUpdateRequest,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileAmenityError,
    TenantRentalProfileBudgetError,
    TenantRentalProfileConsentRequiredError,
    TenantRentalProfileConsentVersionError,
    TenantRentalProfileIncompleteError,
    TenantRentalProfileLocationError,
    TenantRentalProfileService,
    TenantRentalProfileStateError,
)


class TenantRentalProfileServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        self.service = TenantRentalProfileService(self.db)
        self.service._profiles = Mock()
        self.service._areas = Mock()
        self.service._amenities = Mock()

    @staticmethod
    def make_profile(
        *,
        status: str = "inactive",
        complete: bool = True,
        consent_version: str | None = None,
        consented_at: datetime | None = None,
    ) -> TenantRentalProfile:
        profile = TenantRentalProfile(
            profile_id=4,
            tenant_id=6,
            minimum_budget=Decimal("1000.00"),
            maximum_budget=Decimal("5000.00") if complete else None,
            preferred_room_type="single_room",
            expected_move_in_date=date.today() + timedelta(days=14),
            expected_duration_months=12,
            participation_status=status,
            consent_version=consent_version,
            consented_at=consented_at,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            preferred_locations=(
                [Area(area_id=3, name="Rosebank")] if complete else []
            ),
            required_amenities=[Amenity(amenity_id=5, name="Parking")],
        )
        return profile

    def test_create_profile_is_idempotent_for_provisioned_tenants(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile

        result, created = self.service.create_for_tenant(6)

        self.assertFalse(created)
        self.assertEqual(result.profile_id, 4)
        self.service._profiles.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_update_preferences_resolves_area_and_catalog_amenity(self) -> None:
        profile = self.make_profile()
        area = Area(area_id=8, name="Sandton")
        amenity = Amenity(amenity_id=9, name="Wi-Fi")
        self.service._profiles.get_for_tenant.return_value = profile
        self.service._areas.list_by_ids.return_value = [area]
        self.service._amenities.get_by_names.return_value = [amenity]

        response = self.service.update_preferences(
            6,
            TenantRentalProfileUpdateRequest(
                maximum_budget="6500.00",
                preferred_area_ids=[8],
                required_amenities=["Wi-Fi"],
            ),
        )

        self.assertEqual(profile.maximum_budget, Decimal("6500.00"))
        self.assertEqual(profile.preferred_locations, [area])
        self.assertEqual(profile.required_amenities, [amenity])
        self.assertEqual(response.required_amenities, ["Wi-Fi"])
        self.db.commit.assert_called_once()

    def test_update_rejects_range_inconsistent_with_existing_budget(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile

        with self.assertRaises(TenantRentalProfileBudgetError):
            self.service.update_preferences(
                6,
                TenantRentalProfileUpdateRequest(maximum_budget="500.00"),
            )

        self.assertEqual(profile.maximum_budget, Decimal("5000.00"))
        self.db.commit.assert_not_called()

    def test_invalid_area_or_amenity_does_not_mutate_profile(self) -> None:
        profile = self.make_profile()
        original_locations = list(profile.preferred_locations)
        self.service._profiles.get_for_tenant.return_value = profile
        self.service._areas.list_by_ids.return_value = [
            Area(area_id=8, name="Sandton"),
        ]
        self.service._amenities.get_by_names.return_value = []

        with self.assertRaises(TenantRentalProfileAmenityError):
            self.service.update_preferences(
                6,
                TenantRentalProfileUpdateRequest(
                    preferred_area_ids=[8],
                    required_amenities=["Wi-Fi"],
                ),
            )

        self.assertEqual(profile.preferred_locations, original_locations)
        self.db.commit.assert_not_called()

    def test_unknown_location_is_rejected(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile
        self.service._areas.list_by_ids.return_value = []

        with self.assertRaises(TenantRentalProfileLocationError):
            self.service.update_preferences(
                6,
                TenantRentalProfileUpdateRequest(preferred_area_ids=[99]),
            )

        self.db.commit.assert_not_called()

    def test_activation_requires_complete_profile_and_explicit_consent(
        self,
    ) -> None:
        incomplete = self.make_profile(complete=False)
        self.service._profiles.get_for_tenant.return_value = incomplete

        with self.assertRaises(TenantRentalProfileIncompleteError) as error:
            self.service.activate(
                6,
                ReadyToMoveActivationRequest(
                    consent_accepted=True,
                    consent_version=self.service.CURRENT_CONSENT_VERSION,
                ),
            )

        self.assertEqual(
            set(error.exception.missing_fields),
            {"preferred_locations", "maximum_budget"},
        )
        self.db.commit.assert_not_called()

        with self.assertRaises(TenantRentalProfileConsentRequiredError):
            self.service.activate(
                6,
                ReadyToMoveActivationRequest(
                    consent_accepted=False,
                    consent_version=self.service.CURRENT_CONSENT_VERSION,
                ),
            )
        self.db.commit.assert_not_called()

    def test_activation_requires_current_consent_version(self) -> None:
        self.service._profiles.get_for_tenant.return_value = self.make_profile()

        with self.assertRaises(TenantRentalProfileConsentVersionError):
            self.service.activate(
                6,
                ReadyToMoveActivationRequest(
                    consent_accepted=True,
                    consent_version="old-terms",
                ),
            )

        self.db.commit.assert_not_called()

    def test_activation_records_consent_and_pool_status_atomically(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile

        response = self.service.activate(
            6,
            ReadyToMoveActivationRequest(
                consent_accepted=True,
                consent_version=self.service.CURRENT_CONSENT_VERSION,
            ),
        )

        self.assertEqual(profile.participation_status, "active")
        self.assertEqual(profile.consent_version, "v1")
        self.assertIsNotNone(profile.consented_at)
        self.assertTrue(response.consent_is_current)
        self.db.commit.assert_called_once()

    def test_paused_profile_reactivates_only_with_current_consent_and_complete(
        self,
    ) -> None:
        profile = self.make_profile(
            status="paused",
            consent_version=self.service.CURRENT_CONSENT_VERSION,
            consented_at=datetime.now(timezone.utc),
        )
        self.service._profiles.get_for_tenant.return_value = profile

        response = self.service.reactivate(6)

        self.assertEqual(profile.participation_status, "active")
        self.assertEqual(response.participation_status, "active")
        self.db.commit.assert_called_once()

    def test_paused_profile_with_stale_consent_cannot_reactivate(self) -> None:
        profile = self.make_profile(
            status="paused",
            consent_version="old-terms",
            consented_at=datetime.now(timezone.utc),
        )
        self.service._profiles.get_for_tenant.return_value = profile

        with self.assertRaises(TenantRentalProfileConsentVersionError):
            self.service.reactivate(6)

        self.assertEqual(profile.participation_status, "paused")
        self.db.commit.assert_not_called()

    def test_pause_and_withdraw_preserve_preferences_and_profile(self) -> None:
        profile = self.make_profile(
            status="active",
            consent_version=self.service.CURRENT_CONSENT_VERSION,
            consented_at=datetime.now(timezone.utc),
        )
        self.service._profiles.get_for_tenant.return_value = profile

        paused = self.service.pause(6)
        self.assertEqual(paused.participation_status, "paused")

        withdrawn = self.service.withdraw(6)
        self.assertEqual(withdrawn.participation_status, "inactive")
        self.assertEqual(profile.preferred_locations[0].name, "Rosebank")
        self.assertEqual(profile.consent_version, "v1")
        self.assertEqual(self.db.commit.call_count, 2)
        self.assertEqual(self.db.execute.call_count, 2)
        for call in self.db.execute.call_args_list:
            statement = call.args[0]
            self.assertIn("tenant_profile_id", str(statement))
            self.assertIn(
                ["vacancy_match", "vacancy_updated"],
                statement.compile().params.values(),
            )

    def test_discovery_returns_only_approved_rental_preferences(self) -> None:
        profile = self.make_profile(
            status="active",
            consent_version=self.service.CURRENT_CONSENT_VERSION,
            consented_at=datetime.now(timezone.utc),
        )
        self.service._profiles.count_discoverable.return_value = 3
        self.service._profiles.list_discoverable.return_value = [profile]
        today = date.today()

        page = self.service.discover_eligible_profiles(
            limit=1,
            offset=1,
            today=today,
        )

        self.assertEqual(page.total, 3)
        self.assertEqual(page.limit, 1)
        self.assertEqual(page.offset, 1)
        self.assertTrue(page.has_more)
        self.assertEqual(
            page.items[0].model_dump(),
            {
                "preferred_locations": ["Rosebank"],
                "minimum_budget": Decimal("1000.00"),
                "maximum_budget": Decimal("5000.00"),
                "preferred_room_type": "single_room",
                "expected_move_in_date": today + timedelta(days=14),
                "expected_duration_months": 12,
                "required_amenities": ["Parking"],
            },
        )
        self.assertNotIn("profile_id", page.items[0].model_dump())
        self.service._profiles.count_discoverable.assert_called_once_with(
            self.service.CURRENT_CONSENT_VERSION,
            today,
        )
        self.service._profiles.list_discoverable.assert_called_once_with(
            self.service.CURRENT_CONSENT_VERSION,
            today,
            limit=1,
            offset=1,
        )

    def test_invalid_status_transition_is_rejected(self) -> None:
        profile = self.make_profile(status="inactive")
        self.service._profiles.get_for_tenant.return_value = profile

        with self.assertRaises(TenantRentalProfileStateError):
            self.service.pause(6)

        self.db.commit.assert_not_called()

    def test_update_rolls_back_when_commit_fails(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile
        self.db.commit.side_effect = SQLAlchemyError("write failed")

        with self.assertRaises(SQLAlchemyError):
            self.service.update_preferences(
                6,
                TenantRentalProfileUpdateRequest(maximum_budget="6000.00"),
            )

        self.db.rollback.assert_called_once()

    def test_activation_rolls_back_when_outbox_commit_fails(self) -> None:
        profile = self.make_profile()
        self.service._profiles.get_for_tenant.return_value = profile
        self.db.commit.side_effect = SQLAlchemyError("write failed")

        with self.assertRaises(SQLAlchemyError):
            self.service.activate(
                6,
                ReadyToMoveActivationRequest(
                    consent_accepted=True,
                    consent_version=self.service.CURRENT_CONSENT_VERSION,
                ),
            )

        self.assertEqual(profile.participation_status, "active")
        outbox_event = self.db.add.call_args.args[0]
        self.assertIsInstance(outbox_event, NotificationOutboxEvent)
        self.assertEqual(outbox_event.event_type, "tenant_ready_to_move")
        self.assertGreaterEqual(self.db.rollback.call_count, 1)

    def test_incomplete_profile_completeness_is_returned(self) -> None:
        profile = self.make_profile(complete=False)
        self.service._profiles.get_for_tenant.return_value = profile

        response = self.service.get_for_tenant(6)

        self.assertEqual(response.completeness.percentage, 33)
        self.assertFalse(response.completeness.is_complete)
        self.assertEqual(
            set(response.completeness.missing_fields),
            {"preferred_locations", "maximum_budget"},
        )

    def test_sqlite_profile_and_pool_lifecycle_persists_atomically(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        User.__table__.create(engine)
        Area.__table__.create(engine)
        Amenity.__table__.create(engine)
        TenantRentalProfile.__table__.create(engine)
        tenant_rental_profile_locations.create(engine)
        tenant_rental_profile_amenities.create(engine)
        NotificationOutboxEvent.__table__.create(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE rental_interest_notifications ("
                "tenant_profile_id INTEGER, event_type VARCHAR(32), "
                "status VARCHAR(12), in_app_visible BOOLEAN, "
                "whatsapp_delivery_status VARCHAR(12), "
                "whatsapp_next_attempt_at DATETIME)",
            )

        with Session(engine) as db:
            db.add(
                User(
                    user_id=6,
                    full_name="Tenant",
                    phone_no="+27123456789",
                    email="tenant@example.com",
                ),
            )
            db.add_all(
                [
                    Area(area_id=3, name="Rosebank"),
                    Amenity(amenity_id=5, name="Parking"),
                ],
            )
            db.commit()

            service = TenantRentalProfileService(db)
            created, was_created = service.create_for_tenant(6)
            self.assertTrue(was_created)
            self.assertEqual(created.participation_status, "inactive")

            updated = service.update_preferences(
                6,
                TenantRentalProfileUpdateRequest(
                    maximum_budget="5000.00",
                    expected_move_in_date=date.today() + timedelta(days=14),
                    preferred_area_ids=[3],
                    required_amenities=["Parking"],
                ),
            )
            self.assertTrue(updated.completeness.is_complete)

            active = service.activate(
                6,
                ReadyToMoveActivationRequest(
                    consent_accepted=True,
                    consent_version=service.CURRENT_CONSENT_VERSION,
                ),
            )
            self.assertEqual(active.participation_status, "active")

            service.pause(6)
            service.reactivate(6)
            withdrawn = service.withdraw(6)
            self.assertEqual(withdrawn.participation_status, "inactive")

            persisted = service.get_for_tenant(6)
            self.assertEqual(persisted.preferred_locations[0].name, "Rosebank")
            self.assertEqual(persisted.required_amenities, ["Parking"])
            self.assertEqual(persisted.consent_version, "v1")

        engine.dispose()


if __name__ == "__main__":
    unittest.main()
