from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest
from app.models.vacancy import Vacancy
from app.repositories.tenant_rental_profile_repository import TenantRentalProfileRepository
from app.repositories.vacancy_matching_repository import VacancyMatchingRepository
from app.services.match_review import MATCH_REVIEW_PURPOSE, reviewed_match_facts
from app.services.rental_state_token import RentalStateSigner
from app.services.tenant_rental_profile_service import TenantRentalProfileService
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.repositories.lead_repository import LeadRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.contact_request_repository import (
    ContactRequestRepository,
)
from app.repositories.listing_repository import ListingRepository
from app.repositories.vacancy_repository import VacancyRepository
from app.services.listing_service import ListingService
from app.services.notification_outbox_service import (
    NotificationOutboxService,
)
from app.services.inventory_workflow_guard import lock_listing_workflow
from app.services.security_audit_service import record_security_audit
from app.services.trust_verification_service import (
    TrustVerificationService,
    VerificationRequiredError,
)


ContactRequestDecision = Literal["approved", "rejected", "cancelled"]


class ContactRequestListingUnavailableError(Exception):
    pass


class ContactRequestNotFoundError(Exception):
    pass


class ContactRequestForbiddenError(Exception):
    pass


class ContactRequestStateError(Exception):
    pass


class ContactRequestDuplicateError(Exception):
    pass


class ContactRequestVerificationRequiredError(Exception):
    pass


class ContactRequestMatchAttributionError(Exception):
    pass


class ContactRequestService:
    PENDING_STATUS = "pending"
    LANDLORD_DECISIONS = {"approved", "rejected"}
    TENANT_DECISIONS = {"cancelled"}

    def __init__(self, db: Session) -> None:
        self._db = db
        self._requests = ContactRequestRepository(db)
        self._conversations = ConversationRepository(db)
        self._listings = ListingRepository(db)
        self._leads = LeadRepository(db)
        self._vacancies = VacancyRepository(db)
        self._notification_outbox = NotificationOutboxService(db)
        self._verification = TrustVerificationService(db)

    def create_request(
        self,
        tenant_id: int,
        listing_id: int,
        match_exposure_id: int | None = None,
        *,
        match_review: str | None = None,
    ) -> ContactRequest:
        unavailable = "Listing is not available for contact requests."
        lock_listing_workflow(
            self._db, listing_id, ContactRequestListingUnavailableError,
            archived=ContactRequestListingUnavailableError(unavailable),
            missing=ContactRequestListingUnavailableError(unavailable),
        )
        public_listing = ListingService(self._listings).get_public_listing(
            listing_id
        )
        if public_listing is None:
            raise ContactRequestListingUnavailableError(
                "Listing is not available for contact requests."
            )

        listing = self._listings.get_by_id(listing_id)
        if listing is None:
            raise ContactRequestListingUnavailableError(
                "Listing is not available for contact requests."
            )
        if listing.landlord_id == tenant_id:
            raise ContactRequestForbiddenError(
                "You cannot contact your own listing.",
            )
        try:
            self._verification.require_tenant_enquiry_verification(tenant_id)
        except VerificationRequiredError as exc:
            raise ContactRequestVerificationRequiredError(str(exc)) from exc
        if (
            self._requests.get_pending_for_tenant_listing(
                tenant_id,
                listing_id,
            )
            is not None
        ):
            self._record_duplicate_attempt(tenant_id, listing_id)
            raise ContactRequestDuplicateError(
                "You already have a pending enquiry for this listing.",
            )

        vacancy = self._vacancies.get_open_for_listing(listing_id)
        exposure = None
        if match_exposure_id is not None:
            exposure = self._db.get(
                VacancyMatchExposure,
                match_exposure_id,
            )
            try:
                self._require_current_match(tenant_id, listing, vacancy, exposure, match_review)
            except ContactRequestMatchAttributionError:
                self._db.rollback()
                raise
            if self._db.scalar(
                select(ContactRequest.request_id).where(
                    ContactRequest.match_exposure_id
                    == exposure.exposure_id,
                ),
            ) is not None:
                self._db.rollback()
                raise ContactRequestMatchAttributionError(
                    "The match attribution has already been used.",
                )
        contact_request = ContactRequest(
            listing_id=listing_id,
            vacancy_id=vacancy.vacancy_id if vacancy is not None else None,
            tenant_id=tenant_id,
            status=self.PENDING_STATUS,
            match_exposure_id=(
                exposure.exposure_id if exposure is not None else None
            ),
        )
        try:
            self._requests.add(contact_request)
            history = self._requests.add_history(
                contact_request,
                from_status=None,
                to_status=self.PENDING_STATUS,
                actor_user_id=tenant_id,
            )
            self._notification_outbox.enqueue_enquiry_update(
                history.history_id,
            )
            self._conversations.create_for_contact_request(
                contact_request.request_id,
                tenant_id,
                listing.landlord_id,
            )
            self._leads.ensure_for_contact_request(
                contact_request_id=contact_request.request_id,
                tenant_id=tenant_id,
                landlord_id=listing.landlord_id,
                listing_id=listing_id,
                created_at=contact_request.requested_at or datetime.now(),
                vacancy_id=contact_request.vacancy_id,
            )
            record_security_audit(
                self._db,
                actor_user_id=tenant_id,
                actor_role="tenant",
                action_type="contact_request.created",
                resource_type="listing",
                resource_id=listing_id,
                monitor_abuse=True,
            )
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            if (
                self._requests.get_pending_for_tenant_listing(
                    tenant_id,
                    listing_id,
                )
                is not None
            ):
                self._record_duplicate_attempt(tenant_id, listing_id)
                raise ContactRequestDuplicateError(
                    "You already have a pending enquiry for this listing.",
                ) from exc
            raise
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return contact_request

    def _require_current_match(self, tenant_id, listing, vacancy, exposure, review):
        now = datetime.now()
        invalid = ContactRequestMatchAttributionError(
            "The rental match is no longer current. Refresh your matches and try again.",
        )
        if (
            exposure is None or exposure.tenant_id != tenant_id or vacancy is None
            or vacancy.vacancy_id != exposure.vacancy_id or exposure.exposed_at > now
        ):
            raise invalid
        profile = TenantRentalProfileRepository(self._db).get_for_tenant(tenant_id, for_update=True)
        matching = VacancyMatchingRepository(self._db)
        if profile is None or not matching.match_is_current(
            tenant_id, vacancy.vacancy_id, consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION, now=now,
        ):
            raise invalid
        if review is None:
            # Legacy links can refer only to an unchanged same-day exposure.
            if exposure.exposure_date != now.date() or exposure.exposed_at < max(
                vacancy.updated_at, listing.updated_at,
                profile.updated_at.replace(tzinfo=None),
            ):
                raise invalid
            return
        revision = self._db.scalar(
            select(matching.vacancy_revision()).select_from(Vacancy).where(Vacancy.vacancy_id == vacancy.vacancy_id),
        )
        snapshot = [exposure.exposure_id, reviewed_match_facts(tenant_id, vacancy, listing, profile, revision)]
        if RentalStateSigner(purpose=MATCH_REVIEW_PURPOSE).conflict(review, snapshot, now.astimezone(timezone.utc)):
            raise invalid

    def _record_duplicate_attempt(
        self,
        tenant_id: int,
        listing_id: int,
    ) -> None:
        try:
            record_security_audit(
                self._db,
                actor_user_id=tenant_id,
                actor_role="tenant",
                action_type="contact_request.duplicate_attempt",
                resource_type="listing",
                resource_id=listing_id,
                outcome="failed",
                reason="A duplicate pending enquiry was attempted.",
                monitor_abuse=True,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    def list_for_tenant(self, tenant_id: int) -> list[ContactRequest]:
        return self._requests.list_for_tenant(tenant_id)

    def list_for_landlord(self, landlord_id: int) -> list[ContactRequest]:
        return self._requests.list_for_landlord(landlord_id)

    def list_for_landlord_with_details(
        self,
        landlord_id: int,
    ) -> list[tuple[ContactRequest, str, str, str, int | None]]:
        return self._requests.list_for_landlord_with_details(landlord_id)

    def update_status(
        self,
        actor_id: int,
        request_id: int,
        new_status: ContactRequestDecision,
    ) -> ContactRequest:
        request_and_landlord = self._requests.get_with_listing_landlord(
            request_id
        )
        if request_and_landlord is None:
            raise ContactRequestNotFoundError("Contact request does not exist.")

        contact_request, landlord_id = request_and_landlord
        if contact_request.status != self.PENDING_STATUS:
            raise ContactRequestStateError(
                "Only pending contact requests can be updated."
            )

        if new_status in self.LANDLORD_DECISIONS:
            if landlord_id != actor_id or contact_request.tenant_id == actor_id:
                raise ContactRequestForbiddenError(
                    "Only the listing's landlord can respond to this request."
                )
        elif new_status in self.TENANT_DECISIONS:
            if contact_request.tenant_id != actor_id:
                raise ContactRequestForbiddenError(
                    "Only the requesting tenant can cancel this request."
                )
        else:
            raise ContactRequestStateError(
                "The requested contact-request status is not permitted."
            )

        lock_listing_workflow(
            self._db, contact_request.listing_id, ContactRequestStateError,
            allow_archived=new_status != "approved",
            missing=ContactRequestNotFoundError("Contact request does not exist."),
        )
        self._db.refresh(contact_request)
        if contact_request.status != self.PENDING_STATUS:
            raise ContactRequestStateError("Only pending contact requests can be updated.")
        contact_request.status = new_status
        try:
            history = self._requests.add_history(
                contact_request,
                from_status=self.PENDING_STATUS,
                to_status=new_status,
                actor_user_id=actor_id,
            )
            self._notification_outbox.enqueue_enquiry_update(
                history.history_id,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return contact_request
