import unittest
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.rental_interest_notifications import (
    get_notification_preference_service,
    router,
)
from app.models.user import User
from app.schemas.rental_interest_notification import (
    NotificationDeliveryScheduleResponse,
    NotificationPreferenceCategory,
    NotificationPreferenceChannel,
    NotificationPreferenceSettingResponse,
    NotificationPreferencesResponse,
)
from app.services.notification_preference_service import (
    NotificationPreferenceConsentError,
)


class NotificationPreferenceEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1")
        self.service = Mock()
        self.user = User(user_id=99)
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        self.app.dependency_overrides[
            get_notification_preference_service
        ] = lambda: self.service
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_preferences() -> NotificationPreferencesResponse:
        categories: tuple[NotificationPreferenceCategory, ...] = (
            "vacancy_match",
            "saved_search",
            "enquiry_updates",
            "viewing_updates",
            "rental_interest_updates",
        )
        channels: tuple[NotificationPreferenceChannel, ...] = (
            "in_app",
            "whatsapp",
        )
        return NotificationPreferencesResponse(
            settings=[
                NotificationPreferenceSettingResponse(
                    event_category=category,
                    channel=channel,
                    enabled=False,
                    consented_at=None,
                    updated_at=None,
                    supported=True,
                    available=True,
                )
                for category in categories
                for channel in channels
            ],
            delivery_schedule=NotificationDeliveryScheduleResponse(),
        )

    def test_authenticated_user_reads_own_preferences(self) -> None:
        self.service.get_for_user.return_value = self.make_preferences()

        response = self.client.get(
            "/api/v1/users/me/notification-preferences",
        )

        self.assertEqual(response.status_code, 200)
        self.service.get_for_user.assert_called_once_with(99)
        self.assertEqual(len(response.json()["settings"]), 10)

    def test_delivery_schedule_update_uses_authenticated_user(self) -> None:
        self.service.update_delivery_schedule.return_value = (
            self.make_preferences()
        )

        response = self.client.put(
            "/api/v1/users/me/notification-schedule",
            json={
                "timezone": "Africa/Johannesburg",
                "saved_search_frequency": "daily",
                "quiet_hours_enabled": True,
                "quiet_hours_start": "22:00",
                "quiet_hours_end": "07:00",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.service.update_delivery_schedule.assert_called_once()
        args = self.service.update_delivery_schedule.call_args.args
        self.assertEqual(args[0], 99)
        self.assertEqual(args[1].timezone, "Africa/Johannesburg")
        self.assertEqual(args[1].saved_search_frequency, "daily")

    def test_invalid_quiet_hours_and_timezone_are_rejected(self) -> None:
        invalid_timezone = self.client.put(
            "/api/v1/users/me/notification-schedule",
            json={"timezone": "Not/AZone"},
        )
        invalid_quiet_hours = self.client.put(
            "/api/v1/users/me/notification-schedule",
            json={
                "quiet_hours_enabled": True,
                "quiet_hours_start": "08:00",
                "quiet_hours_end": "08:00",
            },
        )

        self.assertEqual(invalid_timezone.status_code, 422)
        self.assertEqual(invalid_quiet_hours.status_code, 422)
        self.service.update_delivery_schedule.assert_not_called()

    def test_preference_update_uses_authenticated_user_and_explicit_consent(
        self,
    ) -> None:
        self.service.update_for_user.return_value = self.make_preferences()

        response = self.client.put(
            "/api/v1/users/me/notification-preferences/"
            "enquiry_updates/in_app",
            json={"enabled": True, "consent_accepted": True},
        )

        self.assertEqual(response.status_code, 200)
        self.service.update_for_user.assert_called_once()
        args = self.service.update_for_user.call_args.args
        self.assertEqual(args[:3], (99, "enquiry_updates", "in_app"))
        self.assertTrue(args[3].consent_accepted)

    def test_invalid_category_is_rejected(self) -> None:
        response = self.client.put(
            "/api/v1/users/me/notification-preferences/"
            "marketing/in_app",
            json={"enabled": True, "consent_accepted": True},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update_for_user.assert_not_called()

    def test_enabling_without_consent_is_rejected(self) -> None:
        self.service.update_for_user.side_effect = (
            NotificationPreferenceConsentError(
                "Explicit in app notification consent is required.",
            )
        )

        response = self.client.put(
            "/api/v1/users/me/notification-preferences/"
            "vacancy_match/in_app",
            json={"enabled": True},
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
