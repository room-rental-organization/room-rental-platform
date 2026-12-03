import unittest
from datetime import datetime
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.rental_interest_notifications import (
    tenant_dependency,
)
from app.api.v1.endpoints.rental_interest_notifications import (
    get_rental_interest_notification_service,
    router,
)
from app.db.session import get_db
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.rental_interest_notification import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
    RentalInterestNotificationResponse,
)
from app.services.rental_interest_notification_service import (
    NotificationPreferenceConsentError,
    NotificationWhatsAppUnavailableError,
    RentalInterestNotificationNotFoundError,
)


class RentalInterestNotificationEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1")
        self.service = Mock()
        self.user = User(user_id=6)
        self.app.dependency_overrides[get_current_user] = lambda: self.user
        self.app.dependency_overrides[tenant_dependency] = lambda: self.user
        self.app.dependency_overrides[
            get_rental_interest_notification_service
        ] = lambda: self.service
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_notification() -> RentalInterestNotificationResponse:
        return RentalInterestNotificationResponse(
            notification_id=10,
            interest_id=42,
            listing_id=14,
            event_type="interest_status_updated",
            title="Your rental interest was updated",
            body="The landlord updated your interest.",
            created_at=datetime(2026, 11, 12, 12),
            read_at=datetime(2026, 11, 12, 13),
        )

    def test_list_notifications_uses_authenticated_recipient(self) -> None:
        self.service.list_rental_interest_for_user.return_value = [
            self.make_notification(),
        ]

        response = self.client.get(
            "/api/v1/users/me/rental-interest-notifications",
        )

        self.assertEqual(response.status_code, 200)
        self.service.list_rental_interest_for_user.assert_called_once_with(6)
        self.assertEqual(response.json()[0]["notification_id"], 10)

    def test_mark_read_does_not_allow_access_to_another_users_notification(
        self,
    ) -> None:
        self.service.mark_read.side_effect = (
            RentalInterestNotificationNotFoundError(
                "Notification does not exist.",
            )
        )

        response = self.client.patch(
            "/api/v1/users/me/rental-interest-notifications/10/read",
        )

        self.assertEqual(response.status_code, 404)
        self.service.mark_read.assert_called_once_with(6, 10)

    def test_generic_notification_feed_uses_authenticated_user_and_limit(
        self,
    ) -> None:
        self.service.list_for_user.return_value = [self.make_notification()]

        response = self.client.get(
            "/api/v1/users/me/notifications?limit=25",
        )

        self.assertEqual(response.status_code, 200)
        self.service.list_for_user.assert_called_once_with(6, limit=25)

    def test_notification_history_supports_pagination_for_current_user(
        self,
    ) -> None:
        self.service.list_for_user.return_value = [self.make_notification()]
        self.service.count_for_user.return_value = 3

        response = self.client.get(
            "/api/v1/users/me/notifications/history?limit=1&offset=1",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 3)
        self.assertTrue(response.json()["has_more"])
        self.service.list_for_user.assert_called_once_with(
            6,
            limit=1,
            offset=1,
        )
        self.service.count_for_user.assert_called_once_with(6)

    def test_unread_count_and_mark_all_read_are_user_scoped(self) -> None:
        self.service.unread_count_for_user.return_value = 4
        count = self.client.get(
            "/api/v1/users/me/notifications/unread-count",
        )
        self.assertEqual(count.status_code, 200)
        self.assertEqual(count.json(), {"unread_count": 4})
        self.service.unread_count_for_user.assert_called_once_with(6)

        read_at = datetime(2026, 12, 1, 12)
        self.service.mark_all_read.return_value = (4, read_at)
        marked = self.client.patch(
            "/api/v1/users/me/notifications/read-all",
        )
        self.assertEqual(marked.status_code, 200)
        self.assertEqual(marked.json()["updated_count"], 4)
        self.service.mark_all_read.assert_called_once_with(6)

    def test_vacancy_alert_preference_requires_explicit_consent(self) -> None:
        self.service.update_vacancy_match_whatsapp_preference.side_effect = (
            NotificationPreferenceConsentError(
                "Explicit WhatsApp alert consent is required.",
            )
        )

        response = self.client.put(
            "/api/v1/users/me/notification-preferences/"
            "vacancy-match-whatsapp",
            json={"enabled": True},
        )

        self.assertEqual(response.status_code, 422)
        self.service.update_vacancy_match_whatsapp_preference.assert_called_once_with(
            6,
            NotificationPreferenceUpdateRequest(
                enabled=True,
                consent_accepted=False,
            ),
        )

    def test_vacancy_alert_preference_reports_missing_whatsapp_opt_in(
        self,
    ) -> None:
        self.service.update_vacancy_match_whatsapp_preference.side_effect = (
            NotificationWhatsAppUnavailableError(
                "Verify and opt in to WhatsApp before enabling vacancy alerts.",
            )
        )

        response = self.client.put(
            "/api/v1/users/me/notification-preferences/"
            "vacancy-match-whatsapp",
            json={"enabled": True, "consent_accepted": True},
        )

        self.assertEqual(response.status_code, 409)

    def test_in_app_alert_preference_has_separate_consent(self) -> None:
        self.service.update_vacancy_match_preference.return_value = (
            NotificationPreferenceResponse(
                in_app_enabled=True,
                in_app_consented_at=datetime(2026, 11, 12, 12),
                whatsapp_enabled=False,
                whatsapp_consented_at=None,
                whatsapp_available=False,
            )
        )

        response = self.client.put(
            "/api/v1/users/me/notification-preferences/vacancy-match/in-app",
            json={"enabled": True, "consent_accepted": True},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["in_app_enabled"])
        self.service.update_vacancy_match_preference.assert_called_once_with(
            6,
            "in_app",
            NotificationPreferenceUpdateRequest(
                enabled=True,
                consent_accepted=True,
            ),
        )

    def test_landlord_cannot_manage_tenant_vacancy_alert_preference(self) -> None:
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
        session.add_all(
            [
                landlord,
                Role(role_id=2, name="landlord"),
                UserRole(user_id=8, role_id=2),
            ],
        )
        session.commit()
        self.app.dependency_overrides.pop(tenant_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: landlord
        self.app.dependency_overrides[get_db] = lambda: session

        response = self.client.get(
            "/api/v1/users/me/notification-preferences/"
            "vacancy-match-whatsapp",
        )

        self.assertEqual(response.status_code, 403)
        self.service.get_vacancy_match_whatsapp_preference.assert_not_called()
        session.close()
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
