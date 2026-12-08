import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.models.whatsapp import WhatsAppContact
from app.models.notification_preference import NotificationPreference
from app.schemas.rental_interest_notification import (
    NotificationPreferenceUpdateRequest,
)
from app.services.rental_interest_notification_service import (
    NotificationPreferenceConsentError,
    NotificationWhatsAppUnavailableError,
    RentalInterestNotificationNotFoundError,
    RentalInterestNotificationService,
)
from app.services.whatsapp_provider import WhatsAppProviderError
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)


class RentalInterestNotificationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        self.db.scalar.return_value = None
        self.db.scalars.return_value.all.return_value = []
        self.provider = Mock()
        self.service = RentalInterestNotificationService(
            self.db,
            self.provider,
        )
        self.service._notifications = Mock()
        self.service._notifications.list_stale_sending.return_value = []
        self.service._notifications.list_due_in_app.return_value = []

    @staticmethod
    def make_notification(
        *,
        created_at: datetime | None = None,
        in_app_visible: bool = True,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            notification_id=10,
            recipient_user_id=6,
            interest_id=42,
            listing_id=14,
            event_key="rental-interest:42:history:3",
            event_type="interest_status_updated",
            title="Your interest was updated",
            body="The landlord updated your rental interest.",
            read_at=None,
            created_at=created_at or datetime(2026, 11, 12, 12),
            whatsapp_delivery_status="pending",
            whatsapp_attempts=0,
            whatsapp_next_attempt_at=None,
            whatsapp_started_at=None,
            provider_message_id=None,
            last_error=None,
            sent_at=None,
            in_app_visible=in_app_visible,
            status="pending",
            scheduled_at=created_at or datetime(2026, 11, 12, 12),
            processing_at=None,
        )

    def test_notification_read_is_scoped_to_the_recipient(self) -> None:
        self.service._notifications.get_for_user.return_value = None

        with self.assertRaises(RentalInterestNotificationNotFoundError):
            self.service.mark_read(user_id=6, notification_id=10)

        self.service._notifications.get_for_user.assert_called_once_with(
            6,
            10,
            for_update=True,
        )
        self.db.commit.assert_not_called()

    def test_mark_read_is_idempotent(self) -> None:
        notification = self.make_notification()
        self.service._notifications.get_for_user.return_value = notification

        first_result = self.service.mark_read(user_id=6, notification_id=10)
        first_read_at = first_result.read_at
        second_result = self.service.mark_read(user_id=6, notification_id=10)

        self.assertIsNotNone(first_read_at)
        self.assertEqual(second_result.read_at, first_read_at)
        self.db.commit.assert_called_once()

    def test_unsubscribed_contact_is_not_sent_a_whatsapp_notification(self) -> None:
        notification = self.make_notification()
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = None

        sent_count = self.service.deliver_pending_whatsapp()

        self.assertEqual(sent_count, 0)
        self.assertEqual(notification.whatsapp_delivery_status, "skipped")
        self.assertEqual(notification.status, "sent")
        self.provider.send_template.assert_not_called()
        self.db.add.assert_not_called()

    def test_whatsapp_is_sent_only_with_current_opt_in_and_phone_redaction(
        self,
    ) -> None:
        created_at = datetime(2026, 11, 12, 12)
        notification = self.make_notification(created_at=created_at)
        notification.title = "Your room at +27123456789 was updated"
        notification.body = "Contact at +27123456789"
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=created_at - timedelta(days=1),
            opted_in_at=created_at - timedelta(hours=1),
            opted_out_at=None,
        )
        self.provider.send_template.return_value = "wamid.123"

        with (
            patch(
                "app.services.rental_interest_notification_service."
                "decrypt_phone_number",
                return_value="+27111111111",
            ),
            patch(
                "app.services.rental_interest_notification_service."
                "get_settings",
                return_value=SimpleNamespace(
                    whatsapp_message_template_name="rental_message_notification",
                    notification_processing_timeout_seconds=1800,
                ),
            ),
        ):
            sent_count = self.service.deliver_pending_whatsapp()

        self.assertEqual(sent_count, 1)
        self.assertEqual(notification.whatsapp_delivery_status, "sent")
        self.assertEqual(notification.status, "sent")
        self.assertEqual(notification.provider_message_id, "wamid.123")
        attempt = self.db.add.call_args.args[0]
        self.assertEqual(attempt.channel, "whatsapp")
        self.assertEqual(attempt.attempt_number, 1)
        self.assertEqual(attempt.outcome, "success")
        self.assertEqual(attempt.provider_reference, "wamid.123")
        self.provider.send_template.assert_called_once()
        message = self.provider.send_template.call_args.args[2]
        self.assertNotIn("+27123456789", message)
        self.assertIn("[phone number removed]", message)
        self.assertIn("Reply STOP", message)

    def test_opt_in_after_notification_does_not_send_old_notification(self) -> None:
        notification = self.make_notification(
            created_at=datetime(2026, 11, 12, 12),
        )
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=datetime(2026, 11, 13),
            opted_in_at=datetime(2026, 11, 13),
            opted_out_at=None,
        )

        sent_count = self.service.deliver_pending_whatsapp()

        self.assertEqual(sent_count, 0)
        self.assertEqual(notification.whatsapp_delivery_status, "skipped")
        self.assertEqual(notification.status, "sent")
        self.provider.send_template.assert_not_called()

    def test_unsubscribed_hidden_notification_is_cancelled(self) -> None:
        notification = self.make_notification(in_app_visible=False)
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = None

        self.service.deliver_pending_whatsapp()

        self.assertEqual(notification.status, "cancelled")
        self.assertEqual(notification.whatsapp_attempts, 0)
        self.db.add.assert_not_called()

    def test_interrupted_delivery_is_recorded_and_not_resent(self) -> None:
        notification = self.make_notification()
        notification.whatsapp_delivery_status = "sending"
        notification.whatsapp_started_at = datetime(2026, 11, 12, 12)
        self.service._notifications.list_stale_sending.return_value = [
            notification,
        ]
        self.service._notifications.get_next_pending_whatsapp.return_value = None

        sent_count = self.service.deliver_pending_whatsapp()

        self.assertEqual(sent_count, 0)
        self.assertEqual(notification.whatsapp_delivery_status, "pending")
        self.assertEqual(notification.status, "pending")
        self.assertIsNone(notification.last_error)
        self.assertIsNone(notification.whatsapp_started_at)
        self.assertEqual(self.service.last_batch_metrics.recovered, 1)
        self.provider.send_template.assert_not_called()

    def test_interrupted_provider_attempt_is_failed_without_duplicate_retry(
        self,
    ) -> None:
        notification = self.make_notification()
        notification.whatsapp_delivery_status = "sending"
        notification.whatsapp_started_at = datetime(2026, 11, 12, 12)
        notification.whatsapp_attempts = 1
        notification.delivery_attempts = [
            SimpleNamespace(
                channel="whatsapp",
                attempt_number=1,
                outcome="pending",
                error_details=None,
            ),
        ]
        self.service._notifications.list_stale_sending.return_value = [
            notification,
        ]
        self.service._notifications.get_next_pending_whatsapp.return_value = None

        self.service.deliver_pending_whatsapp()

        self.assertEqual(notification.whatsapp_delivery_status, "failed")
        self.assertEqual(notification.status, "sent")
        self.assertIn("unknown", notification.last_error)
        self.assertEqual(
            notification.delivery_attempts[0].outcome,
            "failed",
        )
        self.assertEqual(self.service.last_batch_metrics.failed, 1)
        self.provider.send_template.assert_not_called()

    def test_vacancy_alert_preference_requires_explicit_consent(self) -> None:
        with self.assertRaises(NotificationPreferenceConsentError):
            self.service.update_vacancy_match_whatsapp_preference(
                6,
                NotificationPreferenceUpdateRequest(enabled=True),
            )

        self.db.get.assert_not_called()
        self.db.commit.assert_not_called()

    def test_vacancy_alert_preference_requires_verified_whatsapp(self) -> None:
        self.db.get.return_value = None

        with self.assertRaises(NotificationWhatsAppUnavailableError):
            self.service.update_vacancy_match_whatsapp_preference(
                6,
                NotificationPreferenceUpdateRequest(
                    enabled=True,
                    consent_accepted=True,
                ),
            )

        self.db.scalar.assert_not_called()
        self.db.commit.assert_not_called()

    def test_vacancy_alert_preference_records_explicit_consent(self) -> None:
        contact = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=datetime(2026, 11, 12),
            opted_in_at=datetime(2026, 11, 12),
        )
        self.db.get.return_value = contact
        self.db.scalars.return_value.all.return_value = []

        result = self.service.update_vacancy_match_whatsapp_preference(
            6,
            NotificationPreferenceUpdateRequest(
                enabled=True,
                consent_accepted=True,
            ),
        )

        saved = next(
            call.args[0]
            for call in self.db.add.call_args_list
            if isinstance(call.args[0], NotificationPreference)
        )
        self.assertIsInstance(saved, NotificationPreference)
        self.assertTrue(saved.enabled)
        self.assertIsNotNone(saved.consented_at)
        self.assertFalse(result.in_app_enabled)
        self.assertTrue(result.whatsapp_enabled)
        self.assertTrue(result.whatsapp_available)
        self.db.commit.assert_called_once()

    def test_in_app_alerts_are_independently_opted_in(self) -> None:
        self.db.scalars.return_value.all.return_value = []
        self.db.get.return_value = None

        result = self.service.update_vacancy_match_preference(
            6,
            "in_app",
            NotificationPreferenceUpdateRequest(
                enabled=True,
                consent_accepted=True,
            ),
        )

        saved = next(
            call.args[0]
            for call in self.db.add.call_args_list
            if isinstance(call.args[0], NotificationPreference)
        )
        self.assertIsInstance(saved, NotificationPreference)
        self.assertEqual(saved.channel, "in_app")
        self.assertTrue(saved.enabled)
        self.assertTrue(result.in_app_enabled)
        self.assertFalse(result.whatsapp_enabled)
        self.assertFalse(result.whatsapp_available)
        self.db.commit.assert_called_once()

    def test_due_in_app_alert_is_hidden_after_preference_is_disabled(
        self,
    ) -> None:
        notification = SimpleNamespace(
            notification_id=10,
            recipient_user_id=6,
            event_type="vacancy_match",
            created_at=datetime(2026, 12, 1, 8),
            scheduled_at=datetime(2026, 12, 1, 9),
            delivery_attempts=[],
            in_app_visible=True,
            status="pending",
            whatsapp_delivery_status="skipped",
        )
        self.service._notifications.list_due_in_app.return_value = [
            notification,
        ]
        self.db.scalars.return_value.all.return_value = [
            NotificationPreference(
                user_id=6,
                event_category="vacancy_match",
                channel="in_app",
                enabled=False,
            ),
        ]

        with patch(
            "app.services.rental_interest_notification_service."
            "NotificationScheduleService.get_for_users",
            return_value={6: SimpleNamespace()},
        ):
            self.service._activate_due_in_app()

        self.assertFalse(notification.in_app_visible)
        self.assertEqual(notification.status, "cancelled")
        self.assertEqual(notification.delivery_attempts, [])
        self.db.commit.assert_called_once()

    def test_tenant_match_delivery_revalidates_profile_for_owning_landlord(
        self,
    ) -> None:
        profile = SimpleNamespace(
            profile_id=5,
            tenant_id=6,
            participation_status="active",
            consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            consented_at=datetime(2026, 12, 1, 8),
        )
        vacancy = SimpleNamespace(
            vacancy_id=20,
            status="open",
            expires_at=None,
            listing_id=12,
        )
        listing = SimpleNamespace(
            listing_id=12,
            status="active",
            availability_status="available",
            landlord_id=9,
        )
        notification = SimpleNamespace(
            vacancy_id=20,
            listing_id=12,
            event_key="fixture-match",
            created_at=datetime(2026, 12, 2),
            tenant_profile_id=5,
            recipient_user_id=9,
        )
        self.db.get.side_effect = [
            profile,
            vacancy,
            listing,
            listing,
        ]
        self.db.scalar.return_value = "approved"
        self.service._matching_profiles = Mock()
        self.service._matching_profiles.list_eligible_profiles.return_value = [
            profile,
        ]

        self.assertTrue(self.service._tenant_still_matches(notification))
        self.service._matching_profiles.list_eligible_profiles.assert_called_once_with(
            vacancy,
            listing,
            consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            today=self.service._now().date(),
            limit=1,
            offset=0,
            tenant_id=6,
        )

    def test_match_is_rechecked_after_claim_before_provider_submission(self) -> None:
        notification = self.make_notification()
        notification.event_type = "vacancy_match"
        self.service._notifications.get_next_pending_whatsapp.side_effect = [notification, None]
        self.db.get.return_value = Mock()
        self.service._is_enabled_for_notification = Mock(side_effect=[True, False])

        self.assertEqual(self.service.deliver_pending_whatsapp(), 0)
        self.provider.send_template.assert_not_called()
        self.assertEqual(notification.whatsapp_delivery_status, "skipped")
        self.assertEqual(notification.status, "cancelled")
        self.assertFalse(notification.in_app_visible)

    def test_disabled_saved_search_whatsapp_preference_skips_queued_alert(
        self,
    ) -> None:
        notification = self.make_notification()
        notification.event_type = "saved_search_match"
        contact = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.db.scalar.return_value = NotificationPreference(
            user_id=6,
            event_category="saved_search",
            channel="whatsapp",
            enabled=False,
        )
        self.service._saved_search_still_matches = Mock(return_value=True)

        self.assertFalse(
            self.service._is_enabled_for_notification(contact, notification),
        )
        self.service._saved_search_still_matches.assert_not_called()

    def test_disabled_rental_interest_whatsapp_preference_skips_alert(
        self,
    ) -> None:
        notification = self.make_notification()
        notification.event_type = "interest_status_updated"
        contact = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.db.scalar.return_value = NotificationPreference(
            user_id=6,
            event_category="rental_interest_updates",
            channel="whatsapp",
            enabled=False,
        )

        self.assertFalse(
            self.service._is_enabled_for_notification(contact, notification),
        )

    def test_rate_limited_whatsapp_send_is_retried_after_backoff(self) -> None:
        notification = self.make_notification()
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.provider.send_template.side_effect = WhatsAppProviderError(
            "Rate limited.",
            retryable=True,
        )

        with (
            patch(
                "app.services.rental_interest_notification_service."
                "decrypt_phone_number",
                return_value="+27111111111",
            ),
            patch(
                "app.services.rental_interest_notification_service."
                "get_settings",
                return_value=SimpleNamespace(
                    whatsapp_message_template_name="rental_message_notification",
                    notification_max_attempts=3,
                    notification_retry_base_delay_seconds=30,
                    notification_retry_max_delay_seconds=90,
                    notification_processing_timeout_seconds=1800,
                ),
            ),
        ):
            sent_count = self.service.deliver_pending_whatsapp()

        self.assertEqual(sent_count, 0)
        self.assertEqual(notification.whatsapp_delivery_status, "pending")
        self.assertEqual(notification.whatsapp_attempts, 1)
        self.assertEqual(notification.status, "pending")
        self.assertIsNotNone(notification.whatsapp_next_attempt_at)
        self.assertEqual(
            notification.scheduled_at,
            notification.whatsapp_next_attempt_at,
        )
        attempt = self.db.add.call_args.args[0]
        self.assertEqual(attempt.outcome, "failed")
        self.assertNotIn("Rate limited", attempt.error_details)

    def test_retry_delay_is_capped_exponentially(self) -> None:
        notification = self.make_notification()
        notification.whatsapp_attempts = 2
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.provider.send_template.side_effect = WhatsAppProviderError(
            "Rate limited.",
            retryable=True,
        )
        now = datetime(2026, 11, 12, 12)

        with (
            patch(
                "app.services.rental_interest_notification_service."
                "decrypt_phone_number",
                return_value="+27111111111",
            ),
            patch(
                "app.services.rental_interest_notification_service."
                "get_settings",
                return_value=SimpleNamespace(
                    whatsapp_message_template_name="rental_message_notification",
                    notification_max_attempts=5,
                    notification_retry_base_delay_seconds=30,
                    notification_retry_max_delay_seconds=45,
                    notification_processing_timeout_seconds=1800,
                ),
            ),
            patch.object(self.service, "_now", return_value=now),
        ):
            self.service.deliver_pending_whatsapp()

        self.assertEqual(notification.whatsapp_attempts, 3)
        self.assertEqual(
            notification.whatsapp_next_attempt_at,
            now + timedelta(seconds=45),
        )
        self.assertEqual(notification.whatsapp_delivery_status, "pending")

    def test_retryable_failure_becomes_terminal_at_maximum_attempts(
        self,
    ) -> None:
        notification = self.make_notification()
        notification.whatsapp_attempts = 2
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.provider.send_template.side_effect = WhatsAppProviderError(
            "Rate limited.",
            retryable=True,
        )

        with (
            patch(
                "app.services.rental_interest_notification_service."
                "decrypt_phone_number",
                return_value="+27111111111",
            ),
            patch(
                "app.services.rental_interest_notification_service."
                "get_settings",
                return_value=SimpleNamespace(
                    whatsapp_message_template_name="rental_message_notification",
                    notification_max_attempts=3,
                    notification_retry_base_delay_seconds=30,
                    notification_retry_max_delay_seconds=90,
                    notification_processing_timeout_seconds=1800,
                ),
            ),
        ):
            self.service.deliver_pending_whatsapp()

        self.assertEqual(notification.whatsapp_attempts, 3)
        self.assertEqual(notification.whatsapp_delivery_status, "failed")
        self.assertIsNone(notification.whatsapp_next_attempt_at)
        self.assertEqual(self.service.last_batch_metrics.failed, 1)

    def test_terminal_failure_records_safe_error_without_in_app_fallback(
        self,
    ) -> None:
        notification = self.make_notification(in_app_visible=False)
        self.service._notifications.get_next_pending_whatsapp.side_effect = [
            notification,
            None,
        ]
        self.db.get.return_value = WhatsAppContact(
            user_id=6,
            encrypted_phone="encrypted",
            phone_lookup_hash="lookup",
            verified_at=notification.created_at,
            opted_in_at=notification.created_at,
            opted_out_at=None,
        )
        self.provider.send_template.side_effect = WhatsAppProviderError(
            "Provider failed for +27111111111 with private detail.",
            retryable=False,
        )

        with (
            patch(
                "app.services.rental_interest_notification_service."
                "decrypt_phone_number",
                return_value="+27111111111",
            ),
            patch(
                "app.services.rental_interest_notification_service."
                "get_settings",
                return_value=SimpleNamespace(
                    whatsapp_message_template_name="rental_message_notification",
                    notification_max_attempts=3,
                    notification_retry_base_delay_seconds=30,
                    notification_retry_max_delay_seconds=90,
                    notification_processing_timeout_seconds=1800,
                ),
            ),
        ):
            self.service.deliver_pending_whatsapp()

        self.assertEqual(notification.status, "failed")
        attempt = self.db.add.call_args.args[0]
        self.assertEqual(attempt.outcome, "failed")
        self.assertNotIn("+27111111111", attempt.error_details)
        self.assertNotIn("private detail", attempt.error_details)


if __name__ == "__main__":
    unittest.main()
