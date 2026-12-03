import unittest
from datetime import datetime, time

from pydantic import ValidationError

from app.schemas.rental_interest_notification import (
    NotificationDeliveryScheduleUpdateRequest,
)
from app.services.notification_schedule_service import (
    DeliverySchedule,
    NotificationScheduleService,
)


class NotificationScheduleServiceTests(unittest.TestCase):
    def test_daily_digest_uses_local_nine_am_across_dst(self) -> None:
        schedule = DeliverySchedule(timezone="America/New_York")

        before_send = NotificationScheduleService.calculate_delivery_at(
            datetime(2026, 3, 8, 12, 0),
            schedule,
            frequency="daily",
        )
        after_send = NotificationScheduleService.calculate_delivery_at(
            datetime(2026, 3, 8, 14, 0),
            schedule,
            frequency="daily",
        )

        self.assertEqual(before_send, datetime(2026, 3, 8, 13, 0))
        self.assertEqual(after_send, datetime(2026, 3, 9, 13, 0))

    def test_immediate_notification_defers_through_overnight_quiet_hours(
        self,
    ) -> None:
        schedule = DeliverySchedule(
            timezone="Africa/Johannesburg",
            quiet_hours_enabled=True,
            quiet_hours_start=time(22, 0),
            quiet_hours_end=time(7, 0),
        )

        delivery_at = NotificationScheduleService.calculate_delivery_at(
            datetime(2026, 12, 1, 21, 30),
            schedule,
        )

        self.assertEqual(delivery_at, datetime(2026, 12, 2, 5, 0))

    def test_daily_send_inside_quiet_hours_is_deferred_to_quiet_end(self) -> None:
        schedule = DeliverySchedule(
            timezone="Africa/Johannesburg",
            quiet_hours_enabled=True,
            quiet_hours_start=time(22, 0),
            quiet_hours_end=time(10, 0),
        )

        delivery_at = NotificationScheduleService.calculate_delivery_at(
            datetime(2026, 12, 1, 4, 0),
            schedule,
            frequency="daily",
        )

        self.assertEqual(delivery_at, datetime(2026, 12, 1, 8, 0))

    def test_quiet_hours_validation_requires_iana_timezone_and_valid_range(
        self,
    ) -> None:
        with self.assertRaises(ValidationError):
            NotificationDeliveryScheduleUpdateRequest(timezone="Not/AZone")

        with self.assertRaises(ValidationError):
            NotificationDeliveryScheduleUpdateRequest(
                quiet_hours_enabled=True,
                quiet_hours_start=time(8, 0),
                quiet_hours_end=time(8, 0),
            )

    def test_quiet_hours_are_optional_by_default(self) -> None:
        request = NotificationDeliveryScheduleUpdateRequest(
            timezone="Africa/Johannesburg",
        )

        self.assertFalse(request.quiet_hours_enabled)
        self.assertEqual(request.saved_search_frequency, "immediate")


if __name__ == "__main__":
    unittest.main()
