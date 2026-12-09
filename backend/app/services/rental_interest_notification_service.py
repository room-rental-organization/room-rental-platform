import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.repositories.listing_repository import ListingRepository
from app.core.whatsapp_privacy import (
    decrypt_phone_number,
    redact_phone_numbers,
)
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.notification_preference import NotificationPreference
from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.models.saved_search import SavedSearch
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.vacancy import Vacancy
from app.models.whatsapp import WhatsAppContact
from app.repositories.rental_interest_notification_repository import (
    RentalInterestNotificationRepository,
)
from app.repositories.vacancy_matching_repository import (
    VacancyMatchingRepository,
)
from app.schemas.rental_interest_notification import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdateRequest,
)
from app.services.matching_alert_state import (
    MATCH_NOTIFICATION_TYPES, match_notification_source, match_notification_source_time,
    vacancy_alert_is_superseded, vacancy_notification_revision,
)
from app.services.notification_preference_service import (
    DEFAULT_PREFERENCES,
    NotificationPreferenceConsentError,
    NotificationPreferenceService,
    NotificationWhatsAppUnavailableError,
    add_preference_change,
)
from app.services.notification_schedule_service import (
    NotificationScheduleService,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)
from app.services.saved_search_alert_service import SavedSearchAlertService
from app.services.whatsapp_provider import (
    WhatsAppCloudAPI,
    WhatsAppProviderError,
)


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class DeliveryBatchMetrics:
    claimed: int = 0
    sent: int = 0
    failed: int = 0
    retried: int = 0
    skipped: int = 0
    recovered: int = 0


class RentalInterestNotificationNotFoundError(Exception):
    pass


class NotificationService:
    def __init__(
        self,
        db: Session,
        provider: WhatsAppCloudAPI | None = None,
    ) -> None:
        self._db = db
        self._notifications = RentalInterestNotificationRepository(db)
        self._provider = provider or WhatsAppCloudAPI()
        self._matching_profiles = VacancyMatchingRepository(db)
        self.last_batch_metrics = DeliveryBatchMetrics()

    def list_for_user(
        self,
        user_id: int,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[RentalInterestNotification]:
        return self._notifications.list_for_user(
            user_id,
            limit=limit,
            offset=offset,
        )

    def count_for_user(self, user_id: int) -> int:
        return self._notifications.count_for_user(user_id)

    def unread_count_for_user(self, user_id: int) -> int:
        return self._notifications.count_for_user(
            user_id,
            unread_only=True,
        )

    def mark_all_read(self, user_id: int) -> tuple[int, datetime]:
        read_at = self._now()
        updated_count = self._notifications.mark_all_read(user_id, read_at)
        if updated_count:
            self._commit()
        return updated_count, read_at

    def list_rental_interest_for_user(
        self,
        user_id: int,
    ) -> list[RentalInterestNotification]:
        return self._notifications.list_for_user(
            user_id,
            event_types=(
                "interest_registered",
                "interest_status_updated",
                "interest_promoted",
                "interest_expired",
                "opportunity_closed",
                "interest_withdrawn",
            ),
        )

    def mark_read(
        self,
        user_id: int,
        notification_id: int,
    ) -> RentalInterestNotification:
        notification = self._notifications.get_for_user(
            user_id,
            notification_id,
            for_update=True,
        )
        if notification is None:
            raise RentalInterestNotificationNotFoundError(
                "Notification does not exist.",
            )
        if notification.read_at is None:
            notification.read_at = self._now()
            self._commit()
        return notification

    def get_vacancy_match_whatsapp_preference(
        self,
        user_id: int,
    ) -> NotificationPreferenceResponse:
        return self.get_vacancy_match_preferences(user_id)

    def get_vacancy_match_preferences(
        self,
        user_id: int,
    ) -> NotificationPreferenceResponse:
        preferences = self._db.scalars(
            select(NotificationPreference).where(
                NotificationPreference.user_id == user_id,
                NotificationPreference.event_category == "vacancy_match",
            ),
        ).all()
        by_channel = {preference.channel: preference for preference in preferences}
        contact = self._db.get(WhatsAppContact, user_id)
        return NotificationPreferenceResponse(
            in_app_enabled=(
                by_channel["in_app"].enabled if "in_app" in by_channel else False
            ),
            in_app_consented_at=(
                by_channel["in_app"].consented_at
                if "in_app" in by_channel
                else None
            ),
            whatsapp_enabled=(
                by_channel["whatsapp"].enabled
                if "whatsapp" in by_channel
                else False
            ),
            whatsapp_consented_at=(
                by_channel["whatsapp"].consented_at
                if "whatsapp" in by_channel
                else None
            ),
            whatsapp_available=self._contact_is_enabled(contact),
        )

    def update_vacancy_match_whatsapp_preference(
        self,
        user_id: int,
        changes: NotificationPreferenceUpdateRequest,
    ) -> NotificationPreferenceResponse:
        return self.update_vacancy_match_preference(
            user_id,
            "whatsapp",
            changes,
        )

    def update_vacancy_match_preference(
        self,
        user_id: int,
        channel: str,
        changes: NotificationPreferenceUpdateRequest,
    ) -> NotificationPreferenceResponse:
        if channel not in {"in_app", "whatsapp"}:
            raise ValueError("Unsupported vacancy notification channel.")
        if changes.enabled and not changes.consent_accepted:
            raise NotificationPreferenceConsentError(
                f"Explicit {channel.replace('_', ' ')} alert consent is required.",
            )

        contact = (
            self._db.get(WhatsAppContact, user_id)
            if channel == "whatsapp"
            else None
        )
        if (
            channel == "whatsapp"
            and changes.enabled
            and not self._contact_is_enabled(contact)
        ):
            raise NotificationWhatsAppUnavailableError(
                "Verify and opt in to WhatsApp before enabling vacancy alerts.",
            )

        preferences = self._db.scalars(
            select(NotificationPreference)
            .where(
                NotificationPreference.user_id == user_id,
                NotificationPreference.event_category == "vacancy_match",
            )
            .with_for_update(),
        ).all()
        preference = next(
            (
                item
                for item in preferences
                if item.channel == channel
            ),
            None,
        )
        now = self._now()
        previous_enabled = (
            preference.enabled
            if preference is not None
            else DEFAULT_PREFERENCES["vacancy_match"][channel]
        )
        preference_was_missing = preference is None
        if preference is None:
            preference = NotificationPreference(
                user_id=user_id,
                event_category="vacancy_match",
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
        by_channel = {item.channel: item for item in preferences}
        by_channel[channel] = preference
        if channel != "whatsapp":
            contact = self._db.get(WhatsAppContact, user_id)
        result = self._preference_response(by_channel, contact)
        if (
            preference_was_missing
            or previous_enabled != changes.enabled
            or changes.enabled
        ):
            add_preference_change(
                self._db,
                user_id=user_id,
                event_category="vacancy_match",
                channel=channel,
                enabled=changes.enabled,
                consented_at=preference.consented_at,
                changed_at=now,
            )
        self._commit()
        return result

    def _preference_response(
        self,
        preferences: dict[str, NotificationPreference],
        contact: WhatsAppContact | None,
    ) -> NotificationPreferenceResponse:
        in_app = preferences.get("in_app")
        whatsapp = preferences.get("whatsapp")
        return NotificationPreferenceResponse(
            in_app_enabled=in_app.enabled if in_app is not None else False,
            in_app_consented_at=(
                in_app.consented_at if in_app is not None else None
            ),
            whatsapp_enabled=(
                whatsapp.enabled if whatsapp is not None else False
            ),
            whatsapp_consented_at=(
                whatsapp.consented_at if whatsapp is not None else None
            ),
            whatsapp_available=self._contact_is_enabled(contact),
        )

    def deliver_pending_whatsapp(self, *, limit: int = 100) -> int:
        metrics = DeliveryBatchMetrics()
        self.last_batch_metrics = metrics
        self._activate_due_in_app()
        stale_sending = self._notifications.list_stale_sending(
            self._now() - timedelta(
                seconds=get_settings().notification_processing_timeout_seconds,
            ),
        )
        for notification in stale_sending:
            attempt = next(
                (
                    item
                    for item in getattr(notification, "delivery_attempts", [])
                    if item.channel == "whatsapp"
                    and item.attempt_number == notification.whatsapp_attempts
                    and item.outcome == "pending"
                ),
                None,
            )
            notification.whatsapp_started_at = None
            notification.processing_at = None
            if attempt is None:
                notification.whatsapp_delivery_status = "pending"
                notification.whatsapp_next_attempt_at = None
                notification.status = "pending"
                notification.last_error = None
                metrics.recovered += 1
                continue

            notification.whatsapp_delivery_status = "failed"
            notification.whatsapp_next_attempt_at = None
            notification.last_error = (
                "Delivery outcome is unknown after worker interruption."
            )
            notification.status = (
                "sent" if notification.in_app_visible else "failed"
            )
            attempt.outcome = "failed"
            attempt.error_details = (
                "Delivery outcome unknown after worker interruption."
            )
            metrics.failed += 1
        if stale_sending:
            self._commit()
            logger.error(
                "Recovered %s stale notification delivery claims; "
                "%s outcomes were ambiguous",
                metrics.recovered + metrics.failed,
                metrics.failed,
                extra={
                    "event_name": "notification_delivery_claims_recovered",
                    "outcome": "ambiguous" if metrics.failed else "recovered",
                },
            )

        for _ in range(limit):
            notification = self._notifications.get_next_pending_whatsapp(
                self._now(),
            )
            if notification is None:
                break
            metrics.claimed += 1
            self._commit()
            schedule = NotificationScheduleService.get_for_users(
                self._db,
                [notification.recipient_user_id],
            )[notification.recipient_user_id]
            deferred_until = (
                NotificationScheduleService.defer_until_quiet_end(
                    self._now(),
                    schedule,
                )
            )
            if deferred_until > self._now():
                notification.scheduled_at = max(
                    notification.scheduled_at,
                    deferred_until,
                )
                notification.whatsapp_delivery_status = "pending"
                notification.whatsapp_started_at = None
                if notification.event_type not in MATCH_NOTIFICATION_TYPES:
                    notification.status = "sent" if notification.in_app_visible else "pending"
                notification.processing_at = None
                self._commit()
                continue
            contact = self._db.get(
                WhatsAppContact,
                notification.recipient_user_id,
            )
            if not self._is_enabled_for_notification(contact, notification):
                notification.whatsapp_delivery_status = "skipped"
                notification.whatsapp_next_attempt_at = None
                notification.last_error = None
                if notification.event_type in MATCH_NOTIFICATION_TYPES:
                    self._skip_unavailable_match(notification)
                else:
                    notification.status = "sent" if notification.in_app_visible else "cancelled"
                self._commit()
                metrics.skipped += 1
                continue

            attempted_at = self._now()
            notification.processing_at = attempted_at
            notification.whatsapp_attempts += 1
            attempt = NotificationDeliveryAttempt(
                notification_id=notification.notification_id,
                channel="whatsapp",
                attempt_number=notification.whatsapp_attempts,
                outcome="pending",
                provider_status="pending",
                attempted_at=attempted_at,
            )
            self._db.add(attempt)
            self._commit()

            if notification.event_type in MATCH_NOTIFICATION_TYPES:
                self._db.expire_all()
                contact = self._db.get(WhatsAppContact, notification.recipient_user_id)
                if not self._is_enabled_for_notification(contact, notification):
                    self._skip_unavailable_match(notification)
                    notification.last_error = "Match became unavailable before delivery."
                    attempt.outcome = "failed"
                    attempt.provider_status = "failed"
                    attempt.error_details = notification.last_error
                    self._commit()
                    metrics.skipped += 1
                    continue

            try:
                assert contact is not None
                phone_number = decrypt_phone_number(contact.encrypted_phone)
                message = redact_phone_numbers(
                    f"{notification.title}: {notification.body} "
                    "Reply STOP to turn off WhatsApp updates.",
                )
                template_name = (
                    get_settings().whatsapp_room_alert_template_name
                    if notification.event_type
                    in {"saved_search_match", "vacancy_match", "vacancy_updated"}
                    else get_settings().whatsapp_message_template_name
                )
                provider_message_id = self._provider.send_template(
                    phone_number,
                    template_name,
                    message,
                )
            except (RuntimeError, WhatsAppProviderError) as exc:
                settings = get_settings()
                retryable = (
                    isinstance(exc, WhatsAppProviderError)
                    and exc.retryable
                    and notification.whatsapp_attempts
                    < settings.notification_max_attempts
                )
                notification.whatsapp_delivery_status = (
                    "pending" if retryable else "failed"
                )
                retry_at = (
                    self._now()
                    + timedelta(
                        seconds=min(
                            settings.notification_retry_max_delay_seconds,
                            settings.notification_retry_base_delay_seconds
                            * (2 ** (notification.whatsapp_attempts - 1)),
                        ),
                    )
                    if retryable
                    else None
                )
                notification.whatsapp_next_attempt_at = retry_at
                notification.status = (
                    "pending"
                    if retryable
                    else "sent"
                    if notification.in_app_visible
                    else "failed"
                )
                notification.scheduled_at = (
                    retry_at or notification.created_at
                )
                attempt.outcome = "failed"
                attempt.provider_status = "failed"
                attempt.error_details = self._safe_delivery_error(exc)
                notification.last_error = self._safe_delivery_error(exc)
                self._commit()
                if retryable:
                    metrics.retried += 1
                else:
                    metrics.failed += 1
                logger.error(
                    "WhatsApp notification %s failed (%s)",
                    notification.notification_id,
                    type(exc).__name__,
                    extra={
                        "event_name": "external_provider_failure",
                        "provider": "whatsapp",
                        "failure_type": type(exc).__name__,
                        "outcome": "retrying" if retryable else "failed",
                    },
                )
                continue

            notification.whatsapp_delivery_status = "sent"
            notification.whatsapp_next_attempt_at = None
            notification.provider_message_id = provider_message_id
            notification.sent_at = self._now()
            notification.status = "sent"
            notification.last_error = None
            attempt.outcome = "success"
            attempt.provider_reference = provider_message_id
            attempt.provider_status = "sent"
            attempt.error_details = None
            self._commit()
            metrics.sent += 1
        return metrics.sent

    @staticmethod
    def _skip_unavailable_match(notification: RentalInterestNotification) -> None:
        notification.whatsapp_delivery_status = "skipped"
        notification.whatsapp_next_attempt_at = None
        notification.processing_at = None
        if notification.status != "sent":
            notification.in_app_visible = False
            notification.status = "cancelled"

    def _activate_due_in_app(self) -> None:
        now = self._now()
        notifications = self._notifications.list_due_in_app(now)
        if not notifications:
            return
        schedules = NotificationScheduleService.get_for_users(
            self._db,
            [notification.recipient_user_id for notification in notifications],
        )
        categories_by_notification = {
            notification.notification_id: self._in_app_event_category(
                notification.event_type,
            )
            for notification in notifications
        }
        categories = {
            category
            for category in categories_by_notification.values()
            if category is not None
        }
        preferences_by_key = {}
        if categories:
            preferences = self._db.scalars(
                select(NotificationPreference).where(
                    NotificationPreference.user_id.in_(
                        {
                            notification.recipient_user_id
                            for notification in notifications
                        },
                    ),
                    NotificationPreference.event_category.in_(categories),
                    NotificationPreference.channel == "in_app",
                ),
            ).all()
            preferences_by_key = {
                (preference.user_id, preference.event_category): preference
                for preference in preferences
            }
        changed = False
        for notification in notifications:
            category = categories_by_notification[
                notification.notification_id
            ]
            if category is not None:
                preference = preferences_by_key.get(
                    (notification.recipient_user_id, category),
                )
                if preference is None:
                    enabled = DEFAULT_PREFERENCES[category]["in_app"]
                else:
                    enabled = (
                        preference.enabled
                        and self._is_at_or_before(
                            preference.consented_at,
                            notification.created_at,
                        )
                    )
                if enabled and notification.event_type in MATCH_NOTIFICATION_TYPES:
                    enabled = self._tenant_still_matches(notification)
                if not enabled:
                    notification.in_app_visible = False
                    notification.status = (
                        "pending"
                        if notification.whatsapp_delivery_status == "pending"
                        else "processing"
                        if notification.whatsapp_delivery_status == "sending"
                        else "sent"
                        if notification.whatsapp_delivery_status == "sent"
                        else "failed"
                        if notification.whatsapp_delivery_status == "failed"
                        else "cancelled"
                    )
                    changed = True
                    continue

            has_successful_attempt = any(
                attempt.channel == "in_app"
                and attempt.outcome == "success"
                for attempt in notification.delivery_attempts
            )
            if has_successful_attempt:
                continue
            deferred_until = (
                NotificationScheduleService.defer_until_quiet_end(
                    now,
                    schedules[notification.recipient_user_id],
                )
            )
            if deferred_until > now:
                notification.scheduled_at = deferred_until
                continue
            notification.delivery_attempts.append(
                NotificationDeliveryAttempt(
                    channel="in_app",
                    attempt_number=1,
                    outcome="success",
                    attempted_at=now,
                ),
            )
            notification.status = "sent"
            changed = True
        if changed or notifications:
            self._commit()

    @staticmethod
    def _in_app_event_category(event_type: str) -> str | None:
        if event_type == "saved_search_match":
            return "saved_search"
        if event_type in {"vacancy_match", "vacancy_updated"}:
            return "vacancy_match"
        if event_type == "enquiry_updated":
            return "enquiry_updates"
        if event_type == "viewing_updated":
            return "viewing_updates"
        if (
            event_type.startswith("interest_")
            or event_type == "opportunity_closed"
        ):
            return "rental_interest_updates"
        return None

    @staticmethod
    def _safe_delivery_error(error: Exception) -> str:
        return f"WhatsApp delivery failed ({type(error).__name__})."

    def _is_enabled_for_notification(
        self,
        contact: WhatsAppContact | None,
        notification: RentalInterestNotification,
    ) -> bool:
        if not self._contact_is_enabled(contact):
            return False
        assert contact is not None
        if not self._is_at_or_before(
            contact.opted_in_at,
            notification.created_at,
        ):
            return False

        if notification.event_type == "saved_search_match":
            return (
                NotificationPreferenceService.channel_is_enabled(
                    self._db,
                    user_id=notification.recipient_user_id,
                    event_category="saved_search",
                    channel="whatsapp",
                    event_created_at=notification.created_at,
                )
                and self._saved_search_still_matches(notification)
            )

        if notification.event_type in {"vacancy_match", "vacancy_updated"}:
            return (
                NotificationPreferenceService.channel_is_enabled(
                    self._db,
                    user_id=notification.recipient_user_id,
                    event_category="vacancy_match",
                    channel="whatsapp",
                    event_created_at=notification.created_at,
                )
                and self._tenant_still_matches(notification)
            )
        if notification.event_type.startswith("interest_"):
            return NotificationPreferenceService.channel_is_enabled(
                self._db,
                user_id=notification.recipient_user_id,
                event_category="rental_interest_updates",
                channel="whatsapp",
                event_created_at=notification.created_at,
            )
        return True

    def _saved_search_still_matches(
        self,
        notification: RentalInterestNotification,
    ) -> bool:
        listing = (
            self._db.get(Listing, notification.listing_id)
            if notification.listing_id is not None
            else None
        )
        if (
            listing is None
            or not self._listing_is_approved(listing.listing_id)
        ):
            return False
        searches = self._db.scalars(
            select(SavedSearch)
            .options(selectinload(SavedSearch.amenities))
            .where(
                SavedSearch.tenant_id == notification.recipient_user_id,
                SavedSearch.alerts_enabled.is_(True),
                SavedSearch.alerts_opted_in_at.is_not(None),
                SavedSearch.alerts_opted_in_at <= notification.created_at,
            ),
        ).all()
        return any(
            SavedSearchAlertService._matches(search, listing)
            for search in searches
        )

    def _tenant_still_matches(
        self,
        notification: RentalInterestNotification,
    ) -> bool:
        if (
            notification.vacancy_id is None
            or notification.tenant_profile_id is None
        ):
            return False
        source = match_notification_source(self._db, notification.event_key)
        source_at = match_notification_source_time(self._db, source, notification.created_at)
        profile = self._db.get(
            TenantRentalProfile,
            notification.tenant_profile_id,
            populate_existing=True,
        )
        if (
            profile is None
            or profile.participation_status
            != TenantRentalProfileService.ACTIVE_STATUS
            or profile.consent_version
            != TenantRentalProfileService.CURRENT_CONSENT_VERSION
            or not self._is_at_or_before(profile.consented_at, source_at)
            or (source is not None and not self._is_at_or_before(profile.updated_at, source_at))
        ):
            return False
        vacancy = self._db.get(Vacancy, notification.vacancy_id, populate_existing=True)
        if (
            vacancy is None
            or vacancy.listing_id != notification.listing_id
            or vacancy.status != "open"
            or vacancy_alert_is_superseded(
                self._db, vacancy.vacancy_id, vacancy_notification_revision(notification.event_key),
            )
            or (
                vacancy.expires_at is not None
                and vacancy.expires_at <= self._now()
            )
        ):
            return False
        listing = self._db.get(Listing, vacancy.listing_id, populate_existing=True)
        if (
            listing is None
            or listing.status != "active"
            or listing.availability_status != "available"
            or not self._listing_is_approved(listing.listing_id)
        ):
            return False
        if get_settings().strict_publication_enabled and not ListingRepository(self._db).strict_publication_allows_opening(
            listing.listing_id, vacancy.availability_date, self._now(),
        ):
            return False
        if (
            profile.tenant_id != notification.recipient_user_id
            and listing.landlord_id != notification.recipient_user_id
        ):
            return False

        profiles = self._matching_profiles.list_eligible_profiles(
            vacancy,
            listing,
            consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            today=self._now().date(),
            limit=1,
            offset=0,
            tenant_id=profile.tenant_id,
        )
        return bool(profiles)

    def _listing_is_approved(self, listing_id: int | None) -> bool:
        if listing_id is None:
            return False
        latest_decision = self._db.scalar(
            select(ListingModeration.decision)
            .where(ListingModeration.listing_id == listing_id)
            .order_by(
                ListingModeration.decided_at.desc(),
                ListingModeration.moderation_id.desc(),
            )
            .limit(1),
        )
        listing = self._db.get(Listing, listing_id)
        return (
            latest_decision == "approved"
            and listing is not None
            and listing.status == "active"
        )

    @staticmethod
    def _contact_is_enabled(contact: WhatsAppContact | None) -> bool:
        return (
            contact is not None
            and contact.verified_at is not None
            and contact.opted_in_at is not None
            and contact.opted_out_at is None
        )

    @staticmethod
    def _is_at_or_before(
        value: datetime | None,
        reference: datetime,
    ) -> bool:
        if value is None:
            return False
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        if reference.tzinfo is not None:
            reference = reference.astimezone(timezone.utc).replace(tzinfo=None)
        return value <= reference

    def _commit(self) -> None:
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)


RentalInterestNotificationService = NotificationService
