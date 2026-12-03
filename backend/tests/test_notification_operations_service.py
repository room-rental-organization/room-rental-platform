import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock

from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.services.notification_operations_service import (
    NotificationOperationsService,
)


class NotificationOperationsServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        self.db.scalars.return_value.all.return_value = []
        self.service = NotificationOperationsService(self.db)

    def test_metrics_include_channel_attempt_performance_and_safe_reasons(
        self,
    ) -> None:
        self.db.scalar.side_effect = [
            3,
            2,
            1,
            7,
            9,
            datetime(2026, 12, 1, 8),
            None,
        ]
        self.db.execute.side_effect = [
            Mock(one=Mock(return_value=(4, 2, 6))),
            Mock(
                all=Mock(
                    return_value=[
                        ("in_app", "success", 4),
                        ("whatsapp", "success", 3),
                        ("whatsapp", "failed", 1),
                    ],
                ),
            ),
            Mock(
                all=Mock(
                    return_value=[
                        ("WhatsApp delivery failed (ProviderError).", 1),
                    ],
                ),
            ),
            Mock(
                all=Mock(
                    return_value=[
                        ("pending", 5),
                        ("processing", 1),
                        ("failed", 2),
                    ],
                ),
            ),
        ]

        result = self.service.get_metrics(
            now=datetime(2026, 12, 1, 10),
        )

        self.assertEqual(result.pending_notifications, 7)
        self.assertEqual(result.successfully_delivered_notifications, 9)
        self.assertEqual(result.oldest_due_age_seconds, 7200)
        self.assertEqual(result.stuck_processing_notifications, 4)
        self.assertEqual(result.failed_delivery_attempts_15m, 2)
        self.assertEqual(result.delivery_attempts_15m, 6)
        whatsapp = next(
            channel
            for channel in result.channel_performance
            if channel.channel == "whatsapp"
        )
        self.assertEqual(whatsapp.attempts, 4)
        self.assertEqual(whatsapp.succeeded, 3)
        self.assertEqual(whatsapp.failed, 1)
        self.assertEqual(whatsapp.success_rate, 0.75)
        self.assertEqual(result.common_failure_reasons[0].count, 1)
        self.assertEqual(result.pending_outbox_events, 5)
        self.assertEqual(result.processing_outbox_events, 1)
        self.assertEqual(result.failed_outbox_events, 2)
        compiled = self.db.execute.call_args_list[0].args[0].compile()
        self.assertIn("processing_at IS NULL", str(compiled))
        self.assertIn("processing_at <", str(compiled))
        self.assertIn("attempted_at >=", str(compiled))
        self.assertIn(
            datetime(2026, 12, 1, 10) - timedelta(minutes=30),
            compiled.params.values(),
        )
        self.assertIn(
            datetime(2026, 12, 1, 10) - timedelta(minutes=15),
            compiled.params.values(),
        )

    def test_admin_record_projection_omits_recipient_and_message_content(
        self,
    ) -> None:
        notification = RentalInterestNotification(
            notification_id=14,
            recipient_user_id=800,
            event_key="failure-event",
            event_type="saved_search_match",
            notification_type="saved_search",
            title="Private notification title",
            body="Private notification body",
            status="failed",
            scheduled_at=datetime(2026, 12, 1, 9),
            created_at=datetime(2026, 12, 1, 8),
            in_app_visible=False,
            whatsapp_delivery_status="failed",
            whatsapp_attempts=2,
            last_error="WhatsApp delivery failed (ProviderError).",
        )
        notification.delivery_attempts.append(
            NotificationDeliveryAttempt(
                channel="whatsapp",
                attempt_number=2,
                outcome="failed",
                error_details="WhatsApp delivery failed (ProviderError).",
                attempted_at=datetime(2026, 12, 1, 9),
            ),
        )
        self.db.scalars.return_value.all.return_value = [notification]

        records = self.service.list_notifications(
            status_filter="failed",
            limit=20,
            offset=0,
        )

        self.assertEqual(len(records), 1)
        record = records[0].model_dump()
        self.assertNotIn("recipient_user_id", record)
        self.assertNotIn("title", record)
        self.assertNotIn("body", record)
        self.assertEqual(record["attempts"], 2)
        self.assertEqual(
            record["delivery_attempts"][0]["error_details"],
            "WhatsApp delivery failed (ProviderError).",
        )

    def test_outbox_projection_excludes_relationship_ids_and_error_text(
        self,
    ) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=21,
            event_key="saved-search-event",
            event_type="saved_search_match",
            vacancy_id=81,
            saved_search_id=400,
            status="failed",
            attempts=3,
            available_at=datetime(2026, 12, 1, 10),
            created_at=datetime(2026, 12, 1, 9),
            last_error="Provider failed for private@example.test",
        )
        self.db.scalars.return_value.all.return_value = [event]

        records = self.service.list_outbox_events(
            status_filter=None,
            limit=20,
            offset=0,
        )

        self.assertEqual(len(records), 1)
        record = records[0].model_dump()
        self.assertTrue(record["failure_recorded"])
        self.assertNotIn("vacancy_id", record)
        self.assertNotIn("saved_search_id", record)
        self.assertNotIn("last_error", record)
        self.assertNotIn("private@example.test", str(record))
        statement = self.db.scalars.call_args.args[0]
        self.assertEqual(
            statement.compile().params["status_1"],
            ["pending", "processing", "failed"],
        )


if __name__ == "__main__":
    unittest.main()
