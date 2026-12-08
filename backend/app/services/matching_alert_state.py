"""Ordering checks based on the existing outbox and lifecycle IDs."""

from datetime import datetime

from sqlalchemy import select

from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.vacancy import VacancyLifecycleEvent


VACANCY_ALERT_EVENTS = ("vacancy_available", "vacancy_updated", "vacancy_closed", "vacancy_filled")
MATCH_NOTIFICATION_TYPES = {"vacancy_match", "vacancy_updated"}


def vacancy_alert_is_superseded(db, vacancy_id: int, lifecycle_id: int | None) -> bool:
    if lifecycle_id is None:
        return False
    return db.scalar(select(NotificationOutboxEvent.outbox_event_id).where(
        NotificationOutboxEvent.vacancy_id == vacancy_id,
        NotificationOutboxEvent.vacancy_event_id > lifecycle_id,
        NotificationOutboxEvent.event_type.in_(VACANCY_ALERT_EVENTS),
    ).limit(1)) is not None


def match_notification_source(db, event_key: str | None):
    # Match alerts reuse the outbox key with one recipient suffix.
    if not event_key or not event_key.startswith(("vacancy-lifecycle:", "tenant-ready:")):
        return None
    source_key, _, _ = event_key.rpartition(":")
    return db.scalar(select(NotificationOutboxEvent).where(NotificationOutboxEvent.event_key == source_key))


def match_notification_source_time(db, source, fallback: datetime) -> datetime:
    if source is None:
        return fallback
    if source.event_type == "tenant_ready_to_move":
        try:
            # The profile revision is captured in the key before the database
            # writes its transaction timestamp.
            return datetime.fromisoformat(source.event_key.split(":", 2)[2])
        except (IndexError, ValueError):
            pass
    if source.vacancy_event_id is not None:
        occurred_at = db.scalar(select(VacancyLifecycleEvent.occurred_at).where(
            VacancyLifecycleEvent.event_id == source.vacancy_event_id,
        ))
        if occurred_at is not None:
            return occurred_at
    return source.created_at or fallback


def vacancy_notification_revision(event_key: str | None) -> int | None:
    parts = (event_key or "").split(":")
    if len(parts) != 3 or parts[0] != "vacancy-lifecycle" or not parts[1].isascii() or not parts[1].isdigit():
        return None
    return int(parts[1])
