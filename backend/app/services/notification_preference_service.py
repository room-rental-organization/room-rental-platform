from datetime import datetime, timezone
from typing import Final

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.notification_preference import (
    NotificationPreference,
    NotificationPreferenceChange,
)
from app.models.notification_delivery_settings import (
    NotificationDeliverySettings,
)
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.saved_search import SavedSearch
from app.models.whatsapp import WhatsAppContact
from app.schemas.rental_interest_notification import (
    NotificationPreferenceCategory,
    NotificationPreferenceChannel,
    NotificationDeliveryScheduleResponse,
    NotificationDeliveryScheduleUpdateRequest,
    NotificationPreferenceResponse,
    NotificationPreferenceSettingResponse,
    NotificationPreferenceUpdateRequest,
    NotificationPreferencesResponse,
)
from app.services.notification_schedule_service import (
    DeliverySchedule,
    NotificationScheduleService,
)


PREFERENCE_CATEGORIES: Final[tuple[NotificationPreferenceCategory, ...]] = (
    "vacancy_match",
    "saved_search",
    "enquiry_updates",
    "viewing_updates",
    "rental_interest_updates",
)
PREFERENCE_CHANNELS: Final[tuple[NotificationPreferenceChannel, ...]] = (
    "in_app",
    "whatsapp",
)
WHATSAPP_CATEGORIES: Final[frozenset[str]] = frozenset(
    {"vacancy_match", "saved_search", "rental_interest_updates"},
)
DEFAULT_PREFERENCES: Final[dict[str, dict[str, bool]]] = {
    "vacancy_match": {"in_app": False, "whatsapp": False},
    "saved_search": {"in_app": False, "whatsapp": True},
    "enquiry_updates": {"in_app": True, "whatsapp": False},
    "viewing_updates": {"in_app": True, "whatsapp": False},
    "rental_interest_updates": {"in_app": True, "whatsapp": True},
}


class NotificationPreferenceConsentError(Exception):
    pass


class NotificationWhatsAppUnavailableError(Exception):
    pass


class NotificationPreferenceUnavailableError(Exception):
    pass


def add_preference_change(
    db: Session,
    *,
    user_id: int,
    event_category: str,
    channel: str,
    enabled: bool,
    consented_at: datetime | None,
    changed_at: datetime,
    saved_search_id: int | None = None,
) -> None:
    db.add(
        NotificationPreferenceChange(
            user_id=user_id,
            saved_search_id=saved_search_id,
            event_category=event_category,
            channel=channel,
            enabled=enabled,
            consent_action="granted" if enabled else "withdrawn",
            consented_at=consented_at,
            changed_at=changed_at,
        ),
    )


class NotificationPreferenceService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_for_user(self, user_id: int) -> NotificationPreferencesResponse:
        preferences = self._db.scalars(
            select(NotificationPreference).where(
                NotificationPreference.user_id == user_id,
            ),
        ).all()
        by_key = {
            (preference.event_category, preference.channel): preference
            for preference in preferences
        }
        contact = self._db.get(WhatsAppContact, user_id)
        delivery_settings = self._db.get(
            NotificationDeliverySettings,
            user_id,
        )
        whatsapp_available = self._contact_is_enabled(contact)
        settings = []
        for category in PREFERENCE_CATEGORIES:
            for channel in PREFERENCE_CHANNELS:
                supported = self._is_supported(category, channel)
                preference = by_key.get((category, channel))
                settings.append(
                    NotificationPreferenceSettingResponse(
                        event_category=category,
                        channel=channel,
                        enabled=(
                            preference.enabled
                            if preference is not None
                            else DEFAULT_PREFERENCES[category][channel]
                        ),
                        consented_at=(
                            preference.consented_at
                            if preference is not None
                            else None
                        ),
                        updated_at=(
                            preference.updated_at
                            if preference is not None
                            else None
                        ),
                        supported=supported,
                        available=(
                            supported
                            and (
                                channel != "whatsapp"
                                or whatsapp_available
                            )
                        ),
                    ),
                )
        frequency = (
            delivery_settings.saved_search_frequency
            if delivery_settings is not None
            else "immediate"
        )
        return NotificationPreferencesResponse(
            settings=settings,
            frequency=frequency,
            delivery_schedule=NotificationDeliveryScheduleResponse(
                timezone=(
                    delivery_settings.timezone
                    if delivery_settings is not None
                    else "UTC"
                ),
                saved_search_frequency=frequency,
                quiet_hours_enabled=(
                    delivery_settings.quiet_hours_enabled
                    if delivery_settings is not None
                    else False
                ),
                quiet_hours_start=(
                    delivery_settings.quiet_hours_start
                    if delivery_settings is not None
                    else None
                ),
                quiet_hours_end=(
                    delivery_settings.quiet_hours_end
                    if delivery_settings is not None
                    else None
                ),
            ),
        )

    def update_delivery_schedule(
        self,
        user_id: int,
        changes: NotificationDeliveryScheduleUpdateRequest,
    ) -> NotificationPreferencesResponse:
        now = self._now()
        try:
            settings = self._db.scalar(
                select(NotificationDeliverySettings)
                .where(NotificationDeliverySettings.user_id == user_id)
                .with_for_update(),
            )
            if settings is None:
                settings = NotificationDeliverySettings(user_id=user_id)
                self._db.add(settings)
            settings.timezone = changes.timezone
            settings.saved_search_frequency = (
                changes.saved_search_frequency
            )
            settings.quiet_hours_enabled = changes.quiet_hours_enabled
            settings.quiet_hours_start = changes.quiet_hours_start
            settings.quiet_hours_end = changes.quiet_hours_end
            settings.updated_at = now
            delivery_schedule = DeliverySchedule(
                timezone=changes.timezone,
                saved_search_frequency=changes.saved_search_frequency,
                quiet_hours_enabled=changes.quiet_hours_enabled,
                quiet_hours_start=changes.quiet_hours_start,
                quiet_hours_end=changes.quiet_hours_end,
            )
            delivery_at = NotificationScheduleService.calculate_delivery_at(
                now,
                delivery_schedule,
                frequency=changes.saved_search_frequency,
            )
            pending_search_events = self._db.scalars(
                select(NotificationOutboxEvent)
                .join(
                    SavedSearch,
                    SavedSearch.saved_search_id
                    == NotificationOutboxEvent.saved_search_id,
                )
                .where(
                    SavedSearch.tenant_id == user_id,
                    NotificationOutboxEvent.event_type
                    == "saved_search_match",
                    NotificationOutboxEvent.status == "pending",
                )
                .with_for_update(),
            ).all()
            for event in pending_search_events:
                event.available_at = delivery_at
                event.delivery_frequency = changes.saved_search_frequency
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return self.get_for_user(user_id)

    def update_for_user(
        self,
        user_id: int,
        event_category: str,
        channel: str,
        changes: NotificationPreferenceUpdateRequest,
    ) -> NotificationPreferencesResponse:
        if (
            event_category not in PREFERENCE_CATEGORIES
            or channel not in PREFERENCE_CHANNELS
        ):
            raise NotificationPreferenceUnavailableError(
                "This notification preference is not supported.",
            )
        if not self._is_supported(event_category, channel):
            raise NotificationPreferenceUnavailableError(
                "WhatsApp updates are not available for this notification type.",
            )
        if changes.enabled and not changes.consent_accepted:
            raise NotificationPreferenceConsentError(
                f"Explicit {channel.replace('_', ' ')} notification consent "
                "is required.",
            )

        now = self._now()
        if channel == "whatsapp" and changes.enabled:
            contact = self._db.get(WhatsAppContact, user_id)
            if not self._contact_is_enabled(contact):
                raise NotificationWhatsAppUnavailableError(
                    "Verify and opt in to WhatsApp before enabling alerts.",
                )

        try:
            preference = self._db.scalar(
                select(NotificationPreference)
                .where(
                    NotificationPreference.user_id == user_id,
                    NotificationPreference.event_category == event_category,
                    NotificationPreference.channel == channel,
                )
                .with_for_update(),
            )
            preference_was_missing = preference is None
            previous_enabled = (
                preference.enabled
                if preference is not None
                else DEFAULT_PREFERENCES[event_category][channel]
            )
            if preference is None:
                preference = NotificationPreference(
                    user_id=user_id,
                    event_category=event_category,
                    channel=channel,
                    enabled=changes.enabled,
                    consented_at=now if changes.enabled else None,
                    updated_at=now,
                )
                self._db.add(preference)
            else:
                preference.enabled = changes.enabled
                if changes.enabled:
                    preference.consented_at = now
                preference.updated_at = now

            if (
                preference_was_missing
                or previous_enabled != changes.enabled
                or changes.enabled
            ):
                add_preference_change(
                    self._db,
                    user_id=user_id,
                    event_category=event_category,
                    channel=channel,
                    enabled=changes.enabled,
                    consented_at=preference.consented_at,
                    changed_at=now,
                )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return self.get_for_user(user_id)

    @staticmethod
    def channel_is_enabled(
        db: Session,
        *,
        user_id: int,
        event_category: str,
        channel: str,
        event_created_at: datetime | None = None,
    ) -> bool:
        if not NotificationPreferenceService._is_supported(
            event_category,
            channel,
        ):
            return False
        preference = db.scalar(
            select(NotificationPreference).where(
                NotificationPreference.user_id == user_id,
                NotificationPreference.event_category == event_category,
                NotificationPreference.channel == channel,
            ),
        )
        if preference is None:
            return DEFAULT_PREFERENCES[event_category][channel]
        if not preference.enabled:
            return False
        return (
            event_created_at is None
            or (
                preference.consented_at is not None
                and preference.consented_at <= event_created_at
            )
        )

    @staticmethod
    def _is_supported(event_category: str, channel: str) -> bool:
        return (
            event_category in DEFAULT_PREFERENCES
            and channel in PREFERENCE_CHANNELS
            and (
                channel != "whatsapp"
                or event_category in WHATSAPP_CATEGORIES
            )
        )

    @staticmethod
    def _contact_is_enabled(
        contact: WhatsAppContact | None,
    ) -> bool:
        return (
            contact is not None
            and contact.verified_at is not None
            and contact.opted_in_at is not None
            and contact.opted_out_at is None
        )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)
