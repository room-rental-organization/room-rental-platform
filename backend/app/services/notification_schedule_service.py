from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notification_delivery_settings import (
    NotificationDeliverySettings,
)


DAILY_DIGEST_TIME: Final[time] = time(9, 0)


@dataclass(frozen=True, slots=True)
class DeliverySchedule:
    timezone: str = "UTC"
    saved_search_frequency: str = "immediate"
    quiet_hours_enabled: bool = False
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None


class NotificationScheduleService:
    @staticmethod
    def get_for_users(
        db: Session,
        user_ids: list[int] | set[int],
    ) -> dict[int, DeliverySchedule]:
        unique_ids = sorted(set(user_ids))
        if not unique_ids:
            return {}
        settings = db.scalars(
            select(NotificationDeliverySettings).where(
                NotificationDeliverySettings.user_id.in_(unique_ids),
            ),
        ).all()
        by_user = {setting.user_id: setting for setting in settings}
        return {
            user_id: NotificationScheduleService._as_schedule(
                by_user.get(user_id),
            )
            for user_id in unique_ids
        }

    @staticmethod
    def calculate_delivery_at(
        now: datetime,
        schedule: DeliverySchedule,
        *,
        frequency: str = "immediate",
    ) -> datetime:
        current_utc = (
            now.replace(tzinfo=timezone.utc)
            if now.tzinfo is None
            else now.astimezone(timezone.utc)
        )
        zone = ZoneInfo(schedule.timezone)
        local_now = current_utc.astimezone(zone)

        if frequency == "daily":
            delivery_date = local_now.date()
            candidate = datetime.combine(
                delivery_date,
                DAILY_DIGEST_TIME,
                tzinfo=zone,
            )
            if candidate < local_now:
                candidate = datetime.combine(
                    delivery_date + timedelta(days=1),
                    DAILY_DIGEST_TIME,
                    tzinfo=zone,
                )
        else:
            candidate = local_now

        candidate = NotificationScheduleService._defer_for_quiet_hours(
            candidate,
            schedule,
        )
        return candidate.astimezone(timezone.utc).replace(tzinfo=None)

    @staticmethod
    def defer_until_quiet_end(
        now: datetime,
        schedule: DeliverySchedule,
    ) -> datetime:
        current_utc = (
            now.replace(tzinfo=timezone.utc)
            if now.tzinfo is None
            else now.astimezone(timezone.utc)
        )
        local_now = current_utc.astimezone(ZoneInfo(schedule.timezone))
        deferred = NotificationScheduleService._defer_for_quiet_hours(
            local_now,
            schedule,
        )
        return deferred.astimezone(timezone.utc).replace(tzinfo=None)

    @staticmethod
    def _defer_for_quiet_hours(
        candidate: datetime,
        schedule: DeliverySchedule,
    ) -> datetime:
        start = schedule.quiet_hours_start
        end = schedule.quiet_hours_end
        if (
            not schedule.quiet_hours_enabled
            or start is None
            or end is None
        ):
            return candidate

        local_time = candidate.timetz().replace(tzinfo=None)
        if start < end:
            is_quiet = start <= local_time < end
            end_date = candidate.date()
        else:
            is_quiet = local_time >= start or local_time < end
            end_date = (
                candidate.date() + timedelta(days=1)
                if local_time >= start
                else candidate.date()
            )
        if not is_quiet:
            return candidate
        return datetime.combine(end_date, end, tzinfo=candidate.tzinfo)

    @staticmethod
    def _as_schedule(
        settings: NotificationDeliverySettings | None,
    ) -> DeliverySchedule:
        if settings is None:
            return DeliverySchedule()
        return DeliverySchedule(
            timezone=settings.timezone,
            saved_search_frequency=settings.saved_search_frequency,
            quiet_hours_enabled=settings.quiet_hours_enabled,
            quiet_hours_start=settings.quiet_hours_start,
            quiet_hours_end=settings.quiet_hours_end,
        )
