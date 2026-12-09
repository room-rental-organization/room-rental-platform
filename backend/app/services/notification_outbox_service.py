import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import String, case, cast, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.whatsapp_privacy import redact_phone_numbers
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.notification_digest_item import NotificationDigestItem
from app.models.saved_search import SavedSearch
from app.models.notification_preference import NotificationPreference
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.vacancy import Vacancy, VacancyLifecycleEvent
from app.models.whatsapp import WhatsAppContact
from app.repositories.listing_repository import ListingRepository
from app.repositories.vacancy_matching_repository import (
    VacancyMatchingRepository,
)
from app.services.matching_alert_state import MATCH_NOTIFICATION_TYPES, vacancy_alert_is_superseded
from app.services.saved_search_alert_service import SavedSearchAlertService
from app.services.notification_schedule_service import (
    NotificationScheduleService,
)
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)


logger = logging.getLogger(__name__)


class NotificationOutboxService:
    MAX_EVENT_ATTEMPTS = 5
    PAGE_SIZE = 100
    PROCESSABLE_EVENT_TYPES = (
        "listing_approved",
        "saved_search_match",
        "vacancy_available",
        "vacancy_updated",
        "vacancy_closed",
        "vacancy_filled",
        "tenant_ready_to_move",
        "enquiry_updated",
        "viewing_updated",
    )

    def __init__(self, db: Session) -> None:
        self._db = db
        self._profiles = VacancyMatchingRepository(db)
        self._listings = ListingRepository(db)
        self._saved_searches = SavedSearchAlertService(db)

    def enqueue_listing_approved(
        self,
        listing_id: int,
        *,
        moderation_id: int,
    ) -> None:
        self._db.add(
            NotificationOutboxEvent(
                event_key=f"listing-approved:{listing_id}:{moderation_id}",
                event_type="listing_approved",
                listing_id=listing_id,
                status="pending",
            ),
        )

    def enqueue_vacancy_lifecycle_event(
        self,
        event: VacancyLifecycleEvent,
    ) -> None:
        if event.event_type in {"opened", "resumed"}:
            event_type = "vacancy_available"
        elif event.event_type == "updated" and event.new_status == "open":
            changed_fields = (
                event.event_metadata.get("changed_fields", [])
                if event.event_metadata is not None
                else []
            )
            if not {"availability_date", "monthly_rent"}.intersection(
                changed_fields,
            ):
                return
            event_type = "vacancy_updated"
        elif event.event_type == "filled":
            self._add_vacancy_event(
                event,
                event_type="vacancy_filled",
                event_key=f"vacancy-filled:{event.event_id}",
            )
            return
        elif event.event_type in {
            "paused",
            "cancelled",
            "expired",
        }:
            event_type = "vacancy_closed"
        else:
            return

        self._add_vacancy_event(
            event,
            event_type=event_type,
            event_key=f"vacancy-lifecycle:{event.event_id}",
        )
        if event_type in {"vacancy_available", "vacancy_updated"}:
            self._enqueue_saved_search_match_events(event)

    def enqueue_tenant_ready_to_move(
        self,
        profile: TenantRentalProfile,
    ) -> None:
        if (
            profile.participation_status
            != TenantRentalProfileService.ACTIVE_STATUS
            or profile.consent_version
            != TenantRentalProfileService.CURRENT_CONSENT_VERSION
            or profile.consented_at is None
        ):
            return
        self._db.add(
            NotificationOutboxEvent(
                event_key=(
                    f"tenant-ready:{profile.profile_id}:"
                    f"{profile.updated_at.isoformat()}"
                ),
                event_type="tenant_ready_to_move",
                tenant_profile_id=profile.profile_id,
                status="pending",
            ),
        )

    def enqueue_enquiry_update(self, history_id: int) -> None:
        self._db.add(
            NotificationOutboxEvent(
                event_key=f"enquiry-update:{history_id}",
                event_type="enquiry_updated",
                contact_request_history_id=history_id,
                status="pending",
            ),
        )

    def enqueue_viewing_update(self, history_id: int) -> None:
        self._db.add(
            NotificationOutboxEvent(
                event_key=f"viewing-update:{history_id}",
                event_type="viewing_updated",
                lead_history_id=history_id,
                status="pending",
            ),
        )

    def _add_vacancy_event(
        self,
        event: VacancyLifecycleEvent,
        *,
        event_type: str,
        event_key: str,
    ) -> None:
        self._db.add(
            NotificationOutboxEvent(
                event_key=event_key,
                event_type=event_type,
                vacancy_id=event.vacancy_id,
                vacancy_event_id=event.event_id,
                status="pending",
            ),
        )

    def _enqueue_saved_search_match_events(
        self,
        event: VacancyLifecycleEvent,
    ) -> None:
        vacancy = self._db.get(Vacancy, event.vacancy_id)
        if vacancy is None or vacancy.status != "open":
            return
        listing = self._listings.get_by_id(vacancy.listing_id)
        if (
            listing is None
            or listing.status != "active"
            or listing.availability_status != "available"
            or not self._listing_is_approved(listing.listing_id)
        ):
            return

        if get_settings().strict_publication_enabled and not self._listings.strict_publication_allows_opening(
            listing.listing_id, vacancy.availability_date, self._now(),
        ):
            return
        matched_search_ids = (
            self._saved_searches.matching_search_ids_for_vacancy(
                vacancy,
                listing,
                event_created_at=event.occurred_at,
            )
        )
        if not matched_search_ids:
            return
        searches = self._db.scalars(
            select(SavedSearch).where(
                SavedSearch.saved_search_id.in_(matched_search_ids),
            ),
        ).all()
        schedules = NotificationScheduleService.get_for_users(
            self._db,
            [search.tenant_id for search in searches],
        )
        for saved_search in searches:
            saved_search_id = saved_search.saved_search_id
            delivery_schedule = schedules[saved_search.tenant_id]
            frequency = delivery_schedule.saved_search_frequency
            scheduled_at = NotificationScheduleService.calculate_delivery_at(
                event.occurred_at,
                delivery_schedule,
                frequency=frequency,
            )
            self._db.add(
                NotificationOutboxEvent(
                    event_key=(
                        f"saved-search-match:{event.event_id}:"
                        f"{saved_search_id}"
                    ),
                    event_type="saved_search_match",
                    vacancy_id=vacancy.vacancy_id,
                    vacancy_event_id=event.event_id,
                    saved_search_id=saved_search_id,
                    status="pending",
                    available_at=scheduled_at,
                    delivery_frequency=frequency,
                ),
            )

    def process_pending_events(self, *, limit: int = 50) -> int:
        self._recover_stale_claims()
        processed_count = 0
        for _ in range(limit):
            event = self._db.scalar(
                select(NotificationOutboxEvent)
                .where(
                    NotificationOutboxEvent.status == "pending",
                    NotificationOutboxEvent.event_type.in_(
                        self.PROCESSABLE_EVENT_TYPES,
                    ),
                    NotificationOutboxEvent.available_at <= self._now(),
                )
                .order_by(
                    NotificationOutboxEvent.available_at,
                    NotificationOutboxEvent.outbox_event_id,
                )
                .limit(1)
                .with_for_update(skip_locked=True),
            )
            if event is None:
                break

            event_id = event.outbox_event_id
            event.status = "processing"
            event.attempts += 1
            event.locked_at = self._now()
            self._commit()

            try:
                self._dispatch(event_id)
            except (RuntimeError, SQLAlchemyError) as exc:
                self._db.rollback()
                self._retry_or_fail(event_id, exc)
                logger.error(
                    "Notification outbox event %s failed (%s)",
                    event_id,
                    type(exc).__name__,
                    extra={"event_name": "notification_outbox_event_failed", "failure_type": type(exc).__name__},
                )
                continue

            current_event = self._db.get(NotificationOutboxEvent, event_id)
            if current_event is not None:
                current_event.status = "processed"
                current_event.processed_at = self._now()
                current_event.locked_at = None
                current_event.last_error = None
                self._commit()
            processed_count += 1
        return processed_count

    def has_due_events(self) -> bool:
        return (
            self._db.scalar(
                select(NotificationOutboxEvent.outbox_event_id)
                .where(
                    NotificationOutboxEvent.status.in_(
                        ("pending", "processing"),
                    ),
                    NotificationOutboxEvent.event_type.in_(
                        self.PROCESSABLE_EVENT_TYPES,
                    ),
                    NotificationOutboxEvent.available_at <= self._now(),
                )
                .limit(1),
            )
            is not None
        )

    def _dispatch(self, event_id: int) -> None:
        event = self._db.get(NotificationOutboxEvent, event_id)
        if event is None or event.status != "processing":
            return
        if event.event_type == "listing_approved":
            self._dispatch_listing_approval(event)
        elif event.event_type == "saved_search_match":
            self._dispatch_saved_search_match(event)
        elif event.event_type in {"vacancy_available", "vacancy_updated"}:
            self._dispatch_vacancy(event)
        elif event.event_type == "vacancy_closed":
            self._cancel_pending_vacancy_alerts(event)
        elif event.event_type == "vacancy_filled":
            self._cancel_pending_vacancy_alerts(event)
        elif event.event_type == "tenant_ready_to_move":
            self._dispatch_tenant_ready_to_move(event)
        elif event.event_type == "enquiry_updated":
            self._dispatch_enquiry(event)
        elif event.event_type == "viewing_updated":
            self._dispatch_viewing(event)

    def _dispatch_enquiry(self, event: NotificationOutboxEvent) -> None:
        if event.contact_request_history_id is None:
            return
        history = self._db.get(
            ContactRequestHistory,
            event.contact_request_history_id,
        )
        if history is None:
            return
        request = self._db.get(ContactRequest, history.request_id)
        if request is None:
            return
        listing = self._listings.get_by_id(request.listing_id)
        if listing is None:
            return
        if history.actor_user_id == request.tenant_id:
            recipient_user_id = listing.landlord_id
            title = "A tenant updated an enquiry"
            body = f"An enquiry for {listing.title} is now {history.to_status}."
        elif history.actor_user_id == listing.landlord_id:
            recipient_user_id = request.tenant_id
            title = "Your enquiry was updated"
            body = (
                f"Your enquiry for {listing.title} is now "
                f"{history.to_status}."
            )
        else:
            return
        self._create_in_app_notification(
            event=event,
            recipient_user_id=recipient_user_id,
            event_type="enquiry_updated",
            title=title,
            body=body,
            listing_id=listing.listing_id,
            contact_request_id=request.request_id,
        )

    def _dispatch_viewing(self, event: NotificationOutboxEvent) -> None:
        if event.lead_history_id is None:
            return
        history = self._db.get(LeadStageHistory, event.lead_history_id)
        if history is None:
            return
        lead = self._db.get(Lead, history.lead_id)
        if lead is None:
            return
        listing = self._listings.get_by_id(lead.listing_id)
        if listing is None:
            return
        if history.actor_user_id == lead.tenant_id:
            recipient_user_id = lead.landlord_id
        elif history.actor_user_id == lead.landlord_id:
            recipient_user_id = lead.tenant_id
        else:
            return
        stage = history.to_stage.replace("_", " ").lower()
        self._create_in_app_notification(
            event=event,
            recipient_user_id=recipient_user_id,
            event_type="viewing_updated",
            title="A viewing update is available",
            body=f"The viewing for {listing.title} is now {stage}.",
            listing_id=listing.listing_id,
            contact_request_id=lead.contact_request_id,
            lead_id=lead.lead_id,
        )

    def _create_in_app_notification(
        self,
        *,
        event: NotificationOutboxEvent,
        recipient_user_id: int,
        event_type: str,
        title: str,
        body: str,
        listing_id: int,
        contact_request_id: int | None = None,
        lead_id: int | None = None,
    ) -> None:
        from app.models.rental_interest_notification import (
            NotificationDeliveryAttempt,
            RentalInterestNotification,
        )

        preference_category = {
            "enquiry_updated": "enquiry_updates",
            "viewing_updated": "viewing_updates",
        }[event_type]
        if not self._preference_user_ids(
            [recipient_user_id],
            event_category=preference_category,
            channel="in_app",
            event_created_at=event.created_at,
            default_enabled=True,
        ):
            return

        notification_event_key = f"{event.event_key}:{recipient_user_id}"
        exists = self._db.scalar(
            select(RentalInterestNotification.notification_id).where(
                RentalInterestNotification.recipient_user_id
                == recipient_user_id,
                RentalInterestNotification.event_key
                == notification_event_key,
            ),
        )
        if exists is not None:
            return

        schedule = NotificationScheduleService.get_for_users(
            self._db,
            [recipient_user_id],
        )[recipient_user_id]
        now = self._now()
        scheduled_at = NotificationScheduleService.calculate_delivery_at(
            now,
            schedule,
        )
        due_now = scheduled_at <= now
        notification = RentalInterestNotification(
            recipient_user_id=recipient_user_id,
            listing_id=listing_id,
            contact_request_id=contact_request_id,
            lead_id=lead_id,
            event_key=notification_event_key,
            event_type=event_type,
            notification_type="general",
            title=redact_phone_numbers(title),
            body=redact_phone_numbers(body),
            status="sent" if due_now else "pending",
            scheduled_at=scheduled_at,
            in_app_visible=True,
            whatsapp_delivery_status="skipped",
        )
        if due_now:
            notification.delivery_attempts.append(
                NotificationDeliveryAttempt(
                    channel="in_app",
                    attempt_number=1,
                    outcome="success",
                ),
            )
        self._db.add(notification)
        self._commit()

    def _dispatch_listing_approval(
        self,
        event: NotificationOutboxEvent,
    ) -> None:
        if event.listing_id is None:
            return
        listing = self._listings.get_by_id(event.listing_id)
        if (
            listing is None
            or listing.status != "active"
            or not self._listing_is_approved(listing.listing_id)
        ):
            return

        matching_tenant_ids = self._saved_searches.matching_tenant_ids(
            listing,
            event_created_at=event.created_at,
        )
        in_app_tenant_ids = self._preference_user_ids(
            matching_tenant_ids,
            event_category="saved_search",
            channel="in_app",
            event_created_at=event.created_at,
            default_enabled=False,
        )
        whatsapp_preference_ids = self._preference_user_ids(
            matching_tenant_ids,
            event_category="saved_search",
            channel="whatsapp",
            event_created_at=event.created_at,
            default_enabled=True,
        )
        whatsapp_tenant_ids = self._whatsapp_contact_ids(
            sorted(whatsapp_preference_ids),
            event.created_at,
        )
        body = (
            f"{listing.title} in {listing.area.name} matches a saved search. "
            f"Monthly rent: R{listing.monthly_rent}."
        )
        self._enqueue_notifications(
            event=event,
            tenant_ids=sorted(in_app_tenant_ids | whatsapp_tenant_ids),
            in_app_tenant_ids=in_app_tenant_ids,
            whatsapp_tenant_ids=whatsapp_tenant_ids,
            listing=listing,
            vacancy_id=None,
            notification_type="saved_search_match",
            title="A room matches your saved search",
            body=body,
        )

    def _dispatch_saved_search_match(
        self,
        event: NotificationOutboxEvent,
    ) -> None:
        if event.saved_search_id is None or event.vacancy_id is None:
            return
        saved_search = self._db.get(SavedSearch, event.saved_search_id)
        vacancy = self._db.get(Vacancy, event.vacancy_id)
        if (
            saved_search is None
            or not saved_search.alerts_enabled
            or saved_search.alerts_opted_in_at is None
            or (
                event.created_at is not None
                and saved_search.alerts_opted_in_at > event.created_at
            )
            or vacancy is None
            or vacancy.status != "open"
            or (
                vacancy.expires_at is not None
                and vacancy.expires_at <= self._now()
            )
        ):
            return
        listing = self._listings.get_by_id(vacancy.listing_id)
        if (
            listing is None
            or listing.status != "active"
            or listing.availability_status != "available"
            or not self._listing_is_approved(listing.listing_id)
        ):
            return

        if get_settings().strict_publication_enabled and not self._listings.strict_publication_allows_opening(
            listing.listing_id, vacancy.availability_date, self._now(),
        ):
            return
        tenant_id = saved_search.tenant_id
        event_created_at = event.created_at or self._now()
        in_app_ids = self._preference_user_ids(
            [tenant_id],
            event_category="saved_search",
            channel="in_app",
            event_created_at=event_created_at,
            default_enabled=False,
        )
        whatsapp_preference_ids = self._preference_user_ids(
            [tenant_id],
            event_category="saved_search",
            channel="whatsapp",
            event_created_at=event_created_at,
            default_enabled=True,
        )
        whatsapp_ids = self._whatsapp_contact_ids(
            sorted(whatsapp_preference_ids),
            event_created_at,
        )
        self._enqueue_notifications(
            event=event,
            tenant_ids=sorted(in_app_ids | whatsapp_ids),
            in_app_tenant_ids=in_app_ids,
            whatsapp_tenant_ids=whatsapp_ids,
            listing=listing,
            vacancy_id=vacancy.vacancy_id,
            notification_type="saved_search_match",
            title="A room matches your saved search",
            body=(
                f"{listing.title} in {listing.area.name} is available from "
                f"{vacancy.availability_date:%d %b %Y} for "
                f"R{vacancy.monthly_rent} per month."
            ),
            saved_search_ids={tenant_id: saved_search.saved_search_id},
            digest_source_keys={
                tenant_id: (
                    f"saved-search-vacancy:{event.vacancy_event_id}:"
                    f"{tenant_id}"
                ),
            },
            scheduled_at=event.available_at,
            scheduled_frequency=(
                event.delivery_frequency
                or "immediate"
            ),
        )

    def _dispatch_vacancy(
        self,
        event: NotificationOutboxEvent,
    ) -> None:
        vacancy = (
            self._db.get(Vacancy, event.vacancy_id)
            if event.vacancy_id is not None
            else None
        )
        if vacancy is None or vacancy.status != "open" or vacancy_alert_is_superseded(
            self._db, vacancy.vacancy_id, event.vacancy_event_id,
        ):
            return
        now = self._now()
        if vacancy.expires_at is not None and vacancy.expires_at <= now:
            return
        listing = self._listings.get_by_id(vacancy.listing_id)
        if (
            listing is None
            or listing.status != "active"
            or listing.availability_status != "available"
            or not self._listing_is_approved(listing.listing_id)
        ):
            return

        if get_settings().strict_publication_enabled and not self._listings.strict_publication_allows_opening(
            listing.listing_id, vacancy.availability_date, now,
        ):
            return
        offset = 0
        while True:
            profiles = self._profiles.list_eligible_profiles(
                vacancy,
                listing,
                consent_version=(
                    TenantRentalProfileService.CURRENT_CONSENT_VERSION
                ),
                today=now.date(),
                limit=self.PAGE_SIZE,
                offset=offset,
            )
            if not profiles:
                break
            candidate_tenant_ids = [profile.tenant_id for profile in profiles]
            in_app_tenant_ids, whatsapp_tenant_ids = (
                self._vacancy_alert_channel_ids(
                    candidate_tenant_ids,
                    event.created_at,
                )
            )
            notification_tenant_ids = sorted(
                in_app_tenant_ids | whatsapp_tenant_ids,
            )
            self._enqueue_notifications(
                event=event,
                tenant_ids=notification_tenant_ids,
                in_app_tenant_ids=in_app_tenant_ids,
                whatsapp_tenant_ids=whatsapp_tenant_ids,
                listing=listing,
                vacancy_id=vacancy.vacancy_id,
                tenant_profile_ids={
                    profile.tenant_id: profile.profile_id
                    for profile in profiles
                },
                notification_type=(
                    "vacancy_updated"
                    if event.event_type == "vacancy_updated"
                    else "vacancy_match"
                ),
                title=(
                    "A vacancy matching your rental profile was updated"
                    if event.event_type == "vacancy_updated"
                    else "A vacancy may match your rental profile"
                ),
                body=(
                    f"{listing.title} in {listing.area.name} is available "
                    f"from {vacancy.availability_date:%d %b %Y} for "
                    f"R{vacancy.monthly_rent} per month."
                ),
            )
            offset += len(profiles)

    def _dispatch_tenant_ready_to_move(
        self,
        event: NotificationOutboxEvent,
    ) -> None:
        if event.tenant_profile_id is None:
            return
        profile = self._db.get(TenantRentalProfile, event.tenant_profile_id)
        if (
            profile is None
            or profile.participation_status
            != TenantRentalProfileService.ACTIVE_STATUS
            or profile.consent_version
            != TenantRentalProfileService.CURRENT_CONSENT_VERSION
            or profile.consented_at is None
        ):
            return

        latest_event_id = self._db.scalar(
            select(NotificationOutboxEvent.outbox_event_id)
            .where(
                NotificationOutboxEvent.event_type
                == "tenant_ready_to_move",
                NotificationOutboxEvent.tenant_profile_id
                == profile.profile_id,
            )
            .order_by(
                NotificationOutboxEvent.created_at.desc(),
                NotificationOutboxEvent.outbox_event_id.desc(),
            )
            .limit(1),
        )
        if latest_event_id != event.outbox_event_id:
            return

        now = self._now()
        landlord_matches: dict[int, tuple[Vacancy, Listing]] = {}
        offset = 0
        while True:
            matches = self._profiles.list_eligible_vacancies(
                profile.profile_id,
                consent_version=(
                    TenantRentalProfileService.CURRENT_CONSENT_VERSION
                ),
                today=now.date(),
                now=now,
                limit=self.PAGE_SIZE,
                offset=offset,
            )
            for vacancy, listing, _ in matches:
                landlord_matches.setdefault(
                    listing.landlord_id,
                    (vacancy, listing),
                )
            if len(matches) < self.PAGE_SIZE:
                break
            offset += len(matches)

        if not landlord_matches:
            return
        event_created_at = event.created_at or now
        in_app_ids, whatsapp_ids = self._vacancy_alert_channel_ids(
            sorted(landlord_matches),
            event_created_at,
        )
        recipient_ids = sorted(in_app_ids | whatsapp_ids)
        if not recipient_ids:
            return
        self._enqueue_notifications(
            event=event,
            tenant_ids=recipient_ids,
            in_app_tenant_ids=in_app_ids,
            whatsapp_tenant_ids=whatsapp_ids,
            listing=landlord_matches[recipient_ids[0]][1],
            vacancy_id=landlord_matches[recipient_ids[0]][0].vacancy_id,
            notification_type="vacancy_match",
            title="A tenant may match your vacancy",
            body=(
                "A tenant rental profile may match your open vacancy. "
                "View the match in your landlord dashboard."
            ),
            tenant_profile_ids={
                landlord_id: profile.profile_id
                for landlord_id in recipient_ids
            },
            listings_by_user={
                landlord_id: landlord_matches[landlord_id][1]
                for landlord_id in recipient_ids
            },
            vacancy_ids_by_user={
                landlord_id: landlord_matches[landlord_id][0].vacancy_id
                for landlord_id in recipient_ids
            },
        )

    def _enqueue_notifications(
        self,
        *,
        event: NotificationOutboxEvent,
        tenant_ids: list[int],
        in_app_tenant_ids: set[int],
        whatsapp_tenant_ids: set[int],
        listing: Listing,
        vacancy_id: int | None,
        notification_type: str,
        title: str,
        body: str,
        tenant_profile_ids: dict[int, int] | None = None,
        saved_search_ids: dict[int, int] | None = None,
        digest_source_keys: dict[int, str] | None = None,
        listings_by_user: dict[int, Listing] | None = None,
        vacancy_ids_by_user: dict[int, int | None] | None = None,
        scheduled_at: datetime | None = None,
        scheduled_frequency: str | None = None,
    ) -> None:
        from app.models.rental_interest_notification import (
            NotificationDeliveryAttempt,
            RentalInterestNotification,
        )

        enabled_tenant_ids = in_app_tenant_ids | whatsapp_tenant_ids
        tenant_ids = sorted(set(tenant_ids) & enabled_tenant_ids)
        if not tenant_ids:
            return
        schedules = NotificationScheduleService.get_for_users(
            self._db,
            tenant_ids,
        )
        now = self._now()
        event_keys = {
            tenant_id: (
                f"saved-search-vacancy:{event.vacancy_event_id}:{tenant_id}"
                if (
                    notification_type == "saved_search_match"
                    and event.event_type == "saved_search_match"
                    and event.vacancy_event_id is not None
                )
                else f"{event.event_key}:{tenant_id}"
            )
            for tenant_id in tenant_ids
        }
        existing_keys = set(
            self._db.scalars(
                select(RentalInterestNotification.event_key).where(
                    RentalInterestNotification.recipient_user_id.in_(
                        tenant_ids,
                    ),
                    RentalInterestNotification.event_key.in_(
                        list(event_keys.values()),
                    ),
                ),
            ).all(),
        )
        notifications = []
        for tenant_id in tenant_ids:
            recipient_listing = (
                listings_by_user.get(tenant_id, listing)
                if listings_by_user is not None
                else listing
            )
            recipient_vacancy_id = (
                vacancy_ids_by_user.get(tenant_id, vacancy_id)
                if vacancy_ids_by_user is not None
                else vacancy_id
            )
            delivery_schedule = schedules[tenant_id]
            frequency = (
                scheduled_frequency
                if scheduled_frequency is not None
                else delivery_schedule.saved_search_frequency
                if notification_type == "saved_search_match"
                else "immediate"
            )
            if scheduled_at is not None:
                delivery_at = max(
                    scheduled_at,
                    NotificationScheduleService.defer_until_quiet_end(
                        now,
                        delivery_schedule,
                    ),
                )
                delivery_at = max(
                    delivery_at,
                    NotificationScheduleService.defer_until_quiet_end(
                        delivery_at,
                        delivery_schedule,
                    ),
                )
            else:
                delivery_at = NotificationScheduleService.calculate_delivery_at(
                    now,
                    delivery_schedule,
                    frequency=frequency,
                )

            if (
                notification_type == "saved_search_match"
                and frequency == "daily"
            ):
                source_key = (
                    digest_source_keys.get(tenant_id)
                    if digest_source_keys is not None
                    else None
                ) or (
                    f"{event.event_key}:{tenant_id}"
                )
                self._enqueue_digest_notification(
                    event=event,
                    tenant_id=tenant_id,
                    listing_id=recipient_listing.listing_id,
                    vacancy_id=recipient_vacancy_id,
                    saved_search_id=(
                        saved_search_ids.get(tenant_id)
                        if saved_search_ids is not None
                        else None
                    ),
                    source_key=source_key,
                    scheduled_at=delivery_at,
                    in_app_visible=tenant_id in in_app_tenant_ids,
                    whatsapp_enabled=tenant_id in whatsapp_tenant_ids,
                )
                continue

            if event_keys[tenant_id] in existing_keys:
                continue
            in_app_visible = tenant_id in in_app_tenant_ids
            # Matching alerts take the same live eligibility path even when due immediately.
            in_app_due = delivery_at <= now and notification_type not in MATCH_NOTIFICATION_TYPES
            notification = RentalInterestNotification(
                recipient_user_id=tenant_id,
                interest_id=None,
                listing_id=recipient_listing.listing_id,
                vacancy_id=recipient_vacancy_id,
                saved_search_id=(
                    saved_search_ids.get(tenant_id)
                    if saved_search_ids is not None
                    else None
                ),
                tenant_profile_id=(
                    tenant_profile_ids.get(tenant_id)
                    if tenant_profile_ids is not None
                    else None
                ),
                in_app_visible=in_app_visible,
                event_key=event_keys[tenant_id],
                event_type=notification_type,
                notification_type=self._notification_type(
                    notification_type,
                ),
                title=redact_phone_numbers(title),
                body=redact_phone_numbers(body),
                status=(
                    "sent"
                    if in_app_visible and in_app_due
                    else "pending"
                ),
                scheduled_at=delivery_at,
                whatsapp_delivery_status=(
                    "pending"
                    if tenant_id in whatsapp_tenant_ids
                    else "skipped"
                ),
            )
            if in_app_visible and in_app_due:
                notification.delivery_attempts.append(
                    NotificationDeliveryAttempt(
                        channel="in_app",
                        attempt_number=1,
                        outcome="success",
                    ),
                )
            notifications.append(notification)
        if notifications:
            self._db.add_all(notifications)
            self._commit()

    def _enqueue_digest_notification(
        self,
        *,
        event: NotificationOutboxEvent,
        tenant_id: int,
        listing_id: int,
        vacancy_id: int | None,
        saved_search_id: int | None,
        source_key: str,
        scheduled_at: datetime,
        in_app_visible: bool,
        whatsapp_enabled: bool,
    ) -> None:
        from app.models.rental_interest_notification import (
            NotificationDeliveryAttempt,
            RentalInterestNotification,
        )

        if self._db.scalar(
            select(NotificationDigestItem.item_id).where(
                NotificationDigestItem.source_key == source_key,
            ),
        ) is not None:
            return

        digest_key = (
            f"saved-search:{tenant_id}:{scheduled_at.isoformat()}"
        )
        notification = self._db.scalar(
            select(RentalInterestNotification)
            .where(RentalInterestNotification.digest_key == digest_key)
            .with_for_update(),
        )
        now = self._now()
        if notification is None:
            notification = RentalInterestNotification(
                recipient_user_id=tenant_id,
                interest_id=None,
                listing_id=None,
                vacancy_id=None,
                saved_search_id=None,
                in_app_visible=in_app_visible,
                event_key=digest_key,
                digest_key=digest_key,
                digest_count=0,
                event_type="saved_search_match",
                notification_type="saved_search",
                title="Your saved-search daily digest",
                body="New rooms match your saved searches.",
                status="pending",
                scheduled_at=scheduled_at,
                whatsapp_delivery_status=(
                    "pending" if whatsapp_enabled else "skipped"
                ),
            )
            self._db.add(notification)
            self._db.flush()
        else:
            notification.in_app_visible = (
                notification.in_app_visible or in_app_visible
            )
            if (
                whatsapp_enabled
                and notification.whatsapp_delivery_status == "skipped"
            ):
                notification.whatsapp_delivery_status = "pending"

        item = NotificationDigestItem(
            notification_id=notification.notification_id,
            outbox_event_id=event.outbox_event_id,
            saved_search_id=saved_search_id,
            listing_id=listing_id,
            vacancy_id=vacancy_id,
            source_key=source_key,
        )
        self._db.add(item)
        notification.digest_count += 1
        recommendation = (
            "recommendation" if notification.digest_count == 1
            else "recommendations"
        )
        notification.body = (
            f"{notification.digest_count} new vacancy {recommendation} "
            "match your saved searches. Review your saved searches to "
            "see the rooms."
        )

        if in_app_visible and scheduled_at <= now:
            has_in_app_attempt = any(
                attempt.channel == "in_app"
                for attempt in notification.delivery_attempts
            )
            if not has_in_app_attempt:
                notification.delivery_attempts.append(
                    NotificationDeliveryAttempt(
                        channel="in_app",
                        attempt_number=1,
                        outcome="success",
                    ),
                )
            notification.status = "sent"
        elif notification.status not in {"sent", "processing"}:
            notification.status = "pending"
        self._commit()

    @staticmethod
    def _notification_type(event_type: str) -> str:
        if event_type == "saved_search_match":
            return "saved_search"
        if event_type in {"vacancy_match", "vacancy_updated"}:
            return "vacancy_match"
        return "general"

    def _cancel_pending_vacancy_alerts(
        self,
        event: NotificationOutboxEvent,
    ) -> None:
        from app.models.rental_interest_notification import (
            RentalInterestNotification,
        )

        if event.vacancy_id is None:
            return
        notification = RentalInterestNotification
        source = NotificationOutboxEvent.__table__.alias("vacancy_alert_source")
        key = cast(notification.recipient_user_id, String)
        source_event = select(source.c.outbox_event_id).where(
            source.c.vacancy_id == event.vacancy_id,
            or_(
                notification.event_key == source.c.event_key + ":" + key,
                notification.event_key == "saved-search-vacancy:" + cast(source.c.vacancy_event_id, String) + ":" + key,
            ),
        ).correlate(notification)
        if event.vacancy_event_id is not None:
            is_older = source.c.vacancy_event_id < event.vacancy_event_id
            older_outbox = or_(
                NotificationOutboxEvent.vacancy_event_id < event.vacancy_event_id,
                NotificationOutboxEvent.vacancy_event_id.is_(None)
                & (NotificationOutboxEvent.outbox_event_id < event.outbox_event_id),
            )
        else:
            is_older = source.c.outbox_event_id < event.outbox_event_id
            older_outbox = NotificationOutboxEvent.outbox_event_id < event.outbox_event_id
        older_notification = or_(
            source_event.where(is_older).exists(),
            ~source_event.exists() & (notification.created_at <= (event.created_at or self._now())),
        )
        self._db.execute(
            update(RentalInterestNotification)
            .where(
                RentalInterestNotification.vacancy_id == event.vacancy_id,
                RentalInterestNotification.whatsapp_delivery_status
                == "pending",
                older_notification,
            )
            .values(
                whatsapp_delivery_status="skipped",
                whatsapp_next_attempt_at=None,
                last_error="Vacancy closed before WhatsApp delivery.",
                status=case(
                    (RentalInterestNotification.status == "sent", "sent"),
                    (RentalInterestNotification.in_app_visible.is_(True), "pending"),
                    else_="cancelled",
                ),
            ),
        )
        self._db.execute(
            update(NotificationOutboxEvent)
            .where(
                NotificationOutboxEvent.vacancy_id == event.vacancy_id,
                older_outbox,
                NotificationOutboxEvent.event_type.in_(
                    ("vacancy_available", "vacancy_updated"),
                ),
                NotificationOutboxEvent.status == "pending",
            )
            .values(
                status="processed",
                processed_at=self._now(),
                last_error="Superseded by vacancy closure.",
            ),
        )
        self._commit()

    def _whatsapp_contact_ids(
        self,
        tenant_ids: list[int],
        event_created_at: datetime,
    ) -> set[int]:
        if not tenant_ids:
            return set()
        contacts = self._db.scalars(
            select(WhatsAppContact).where(
                WhatsAppContact.user_id.in_(tenant_ids),
                WhatsAppContact.verified_at.is_not(None),
                WhatsAppContact.opted_in_at.is_not(None),
                WhatsAppContact.opted_out_at.is_(None),
            ),
        ).all()
        return {
            contact.user_id
            for contact in contacts
            if self._is_at_or_before(
                contact.opted_in_at,
                event_created_at,
            )
        }

    def _vacancy_alert_channel_ids(
        self,
        tenant_ids: list[int],
        event_created_at: datetime,
    ) -> tuple[set[int], set[int]]:
        if not tenant_ids:
            return set(), set()
        in_app_ids = self._preference_user_ids(
            tenant_ids,
            event_category="vacancy_match",
            channel="in_app",
            event_created_at=event_created_at,
            default_enabled=False,
        )
        whatsapp_ids = self._preference_user_ids(
            tenant_ids,
            event_category="vacancy_match",
            channel="whatsapp",
            event_created_at=event_created_at,
            default_enabled=False,
        )
        return (
            in_app_ids,
            self._whatsapp_contact_ids(
                sorted(whatsapp_ids),
                event_created_at,
            ),
        )

    def _preference_user_ids(
        self,
        user_ids: list[int],
        *,
        event_category: str,
        channel: str,
        event_created_at: datetime,
        default_enabled: bool,
    ) -> set[int]:
        if not user_ids:
            return set()
        preferences = self._db.scalars(
            select(NotificationPreference).where(
                NotificationPreference.user_id.in_(user_ids),
                NotificationPreference.event_category == event_category,
                NotificationPreference.channel == channel,
            ),
        ).all()
        by_user = {preference.user_id: preference for preference in preferences}
        enabled_user_ids = set()
        for user_id in user_ids:
            preference = by_user.get(user_id)
            if preference is None:
                if default_enabled:
                    enabled_user_ids.add(user_id)
            elif (
                preference.enabled
                and preference.consented_at is not None
                and preference.consented_at <= event_created_at
            ):
                enabled_user_ids.add(user_id)
        return enabled_user_ids

    def _listing_is_approved(self, listing_id: int) -> bool:
        return (
            self._db.scalar(
                select(ListingModeration.decision)
                .where(ListingModeration.listing_id == listing_id)
                .order_by(
                    ListingModeration.decided_at.desc(),
                    ListingModeration.moderation_id.desc(),
                )
                .limit(1),
            )
            == "approved"
        )

    def _recover_stale_claims(self) -> None:
        now = self._now()
        stale_before = now - timedelta(
            seconds=get_settings().notification_processing_timeout_seconds,
        )
        stale_filter = (
            NotificationOutboxEvent.status == "processing",
            NotificationOutboxEvent.locked_at <= stale_before,
        )
        self._db.execute(
            update(NotificationOutboxEvent)
            .where(
                *stale_filter,
                NotificationOutboxEvent.attempts < self.MAX_EVENT_ATTEMPTS,
            )
            .values(
                status="pending",
                locked_at=None,
                available_at=now,
                last_error=None,
            ),
        )
        failed_claims = self._db.execute(
            update(NotificationOutboxEvent)
            .where(
                *stale_filter,
                NotificationOutboxEvent.attempts >= self.MAX_EVENT_ATTEMPTS,
            )
            .values(
                status="failed",
                locked_at=None,
                last_error=(
                    "Processing claim expired after maximum recovery attempts."
                ),
            ),
        )
        self._commit()
        failed_count = getattr(failed_claims, "rowcount", 0) or 0
        if failed_count:
            logger.error(
                "Stale notification outbox claims exhausted recovery attempts",
                extra={
                    "event_name": "notification_outbox_recovery_exhausted",
                    "batch_size": failed_count,
                    "outcome": "failed",
                },
            )

    def _retry_or_fail(
        self,
        event_id: int,
        error: RuntimeError | SQLAlchemyError,
    ) -> None:
        event = self._db.get(NotificationOutboxEvent, event_id)
        if event is None:
            return
        retry = event.attempts < self.MAX_EVENT_ATTEMPTS
        event.status = "pending" if retry else "failed"
        event.locked_at = None
        event.available_at = self._now() + timedelta(
            seconds=30 * (2 ** max(0, event.attempts - 1)),
        )
        event.last_error = type(error).__name__
        self._commit()

    def _commit(self) -> None:
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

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

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)
