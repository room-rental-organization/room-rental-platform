import unittest
from datetime import datetime
from unittest.mock import Mock

from app.models.notification_preference import (
    NotificationPreference,
    NotificationPreferenceChange,
)
from app.models.notification_delivery_settings import (
    NotificationDeliverySettings,
)
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.whatsapp import WhatsAppContact
from app.schemas.rental_interest_notification import (
    NotificationDeliveryScheduleUpdateRequest,
    NotificationPreferenceUpdateRequest,
)
from app.services.notification_preference_service import (
    NotificationPreferenceConsentError,
    NotificationPreferenceService,
    NotificationPreferenceUnavailableError,
    NotificationWhatsAppUnavailableError,
)


class NotificationPreferenceServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        self.db.scalar.return_value = None
        self.db.scalars.return_value.all.return_value = []
        self.db.get.return_value = None
        self.service = NotificationPreferenceService(self.db)

    def test_settings_include_supported_channels_and_existing_defaults(self) -> None:
        result = self.service.get_for_user(8)
        settings = {
            (setting.event_category, setting.channel): setting
            for setting in result.settings
        }

        self.assertEqual(len(result.settings), 10)
        self.assertTrue(settings[("enquiry_updates", "in_app")].enabled)
        self.assertTrue(settings[("viewing_updates", "in_app")].enabled)
        self.assertFalse(settings[("vacancy_match", "in_app")].enabled)
        self.assertTrue(settings[("saved_search", "whatsapp")].enabled)
        self.assertFalse(
            settings[("enquiry_updates", "whatsapp")].supported,
        )
        self.assertFalse(result.email_supported)
        self.assertTrue(result.frequency_supported)
        self.assertEqual(result.frequency, "immediate")

    def test_enabling_channel_requires_explicit_notification_consent(self) -> None:
        with self.assertRaises(NotificationPreferenceConsentError):
            self.service.update_for_user(
                8,
                "vacancy_match",
                "in_app",
                NotificationPreferenceUpdateRequest(enabled=True),
            )

        self.db.scalar.assert_not_called()
        self.db.commit.assert_not_called()

    def test_whatsapp_requires_verified_current_contact_opt_in(self) -> None:
        with self.assertRaises(NotificationWhatsAppUnavailableError):
            self.service.update_for_user(
                8,
                "vacancy_match",
                "whatsapp",
                NotificationPreferenceUpdateRequest(
                    enabled=True,
                    consent_accepted=True,
                ),
            )

        self.db.scalar.assert_not_called()
        self.db.commit.assert_not_called()

    def test_explicit_enable_is_saved_with_a_grant_audit_record(self) -> None:
        self.db.scalars.return_value.all.side_effect = lambda: [
            call.args[0]
            for call in self.db.add.call_args_list
            if isinstance(call.args[0], NotificationPreference)
        ]
        result = self.service.update_for_user(
            8,
            "saved_search",
            "in_app",
            NotificationPreferenceUpdateRequest(
                enabled=True,
                consent_accepted=True,
            ),
        )

        preference, audit = [
            call.args[0] for call in self.db.add.call_args_list
        ]
        self.assertIsInstance(preference, NotificationPreference)
        self.assertTrue(preference.enabled)
        self.assertIsNotNone(preference.consented_at)
        self.assertIsInstance(audit, NotificationPreferenceChange)
        self.assertEqual(audit.consent_action, "granted")
        self.assertTrue(audit.enabled)
        self.assertTrue(
            next(
                setting.enabled
                for setting in result.settings
                if setting.event_category == "saved_search"
                and setting.channel == "in_app"
            ),
        )
        self.db.commit.assert_called_once()

    def test_unsupported_whatsapp_category_cannot_be_enabled(self) -> None:
        with self.assertRaises(NotificationPreferenceUnavailableError):
            self.service.update_for_user(
                8,
                "enquiry_updates",
                "whatsapp",
                NotificationPreferenceUpdateRequest(
                    enabled=True,
                    consent_accepted=True,
                ),
            )

        self.db.commit.assert_not_called()

    def test_disabling_whatsapp_records_withdrawal_without_changing_profile(
        self,
    ) -> None:
        consented_at = datetime(2026, 11, 20, 10)
        preference = NotificationPreference(
            preference_id=3,
            user_id=8,
            event_category="vacancy_match",
            channel="whatsapp",
            enabled=True,
            consented_at=consented_at,
        )
        self.db.scalar.return_value = preference
        self.db.scalars.return_value.all.return_value = [preference]
        contact = WhatsAppContact(
            user_id=8,
            verified_at=datetime(2026, 11, 19),
            opted_in_at=datetime(2026, 11, 19),
            opted_out_at=None,
        )
        self.db.get.side_effect = (
            lambda model, _user_id: (
                contact if model is WhatsAppContact else None
            )
        )

        result = self.service.update_for_user(
            8,
            "vacancy_match",
            "whatsapp",
            NotificationPreferenceUpdateRequest(enabled=False),
        )

        self.assertFalse(preference.enabled)
        self.assertEqual(preference.consented_at, consented_at)
        audit = self.db.add.call_args.args[0]
        self.assertIsInstance(audit, NotificationPreferenceChange)
        self.assertEqual(audit.consent_action, "withdrawn")
        self.assertFalse(audit.enabled)
        self.assertFalse(
            next(
                setting.enabled
                for setting in result.settings
                if setting.event_category == "vacancy_match"
                and setting.channel == "whatsapp"
            ),
        )
        self.assertNotIn(
            TenantRentalProfile,
            [call.args[0] for call in self.db.get.call_args_list],
        )
        self.db.commit.assert_called_once()

    def test_saved_search_whatsapp_default_preserves_existing_per_search_opt_in(
        self,
    ) -> None:
        self.db.scalar.return_value = None
        self.assertTrue(
            NotificationPreferenceService.channel_is_enabled(
                self.db,
                user_id=8,
                event_category="saved_search",
                channel="whatsapp",
                event_created_at=datetime(2026, 12, 1),
            ),
        )

    def test_delivery_schedule_update_persists_frequency_and_quiet_hours(
        self,
    ) -> None:
        schedule = NotificationDeliverySettings(user_id=8)
        self.db.scalar.return_value = schedule
        self.db.get.side_effect = (
            lambda model, _user_id: (
                schedule
                if model is NotificationDeliverySettings
                else None
            )
        )
        result = self.service.update_delivery_schedule(
            8,
            NotificationDeliveryScheduleUpdateRequest(
                timezone="Africa/Johannesburg",
                saved_search_frequency="daily",
                quiet_hours_enabled=True,
                quiet_hours_start=datetime(2026, 12, 1, 22).time(),
                quiet_hours_end=datetime(2026, 12, 2, 7).time(),
            ),
        )

        self.assertEqual(schedule.timezone, "Africa/Johannesburg")
        self.assertEqual(schedule.saved_search_frequency, "daily")
        self.assertTrue(schedule.quiet_hours_enabled)
        self.assertEqual(result.frequency, "daily")
        self.assertTrue(result.delivery_schedule.quiet_hours_enabled)
        self.db.commit.assert_called_once()

    def test_later_consent_does_not_authorize_an_earlier_notification(self) -> None:
        self.db.scalar.return_value = NotificationPreference(
            user_id=8,
            event_category="vacancy_match",
            channel="whatsapp",
            enabled=True,
            consented_at=datetime(2026, 12, 2),
        )

        self.assertFalse(
            NotificationPreferenceService.channel_is_enabled(
                self.db,
                user_id=8,
                event_category="vacancy_match",
                channel="whatsapp",
                event_created_at=datetime(2026, 12, 1),
            ),
        )


if __name__ == "__main__":
    unittest.main()
