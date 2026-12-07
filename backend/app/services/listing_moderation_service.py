from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.assistant_repository import AssistantRepository
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.repositories.listing_repository import ListingRepository
from app.schemas.listing import ListingResponse
from app.services.inventory_workflow_guard import lock_listing_workflow
from app.services.security_audit_service import record_security_audit
from app.services.saved_search_alert_service import SavedSearchAlertService
from app.services.trust_verification_service import (
    TrustVerificationService,
    VerificationRequiredError,
)


class ModerationListingNotFoundError(Exception):
    pass


class ModerationStateError(Exception):
    pass


class ModerationReasonRequiredError(Exception):
    pass


class ListingModerationService:
    APPROVED_DECISION = "approved"
    PENDING_STATUS = "pending"
    ACTIVE_STATUS = "active"
    DRAFT_STATUS = "draft"
    REMOVED_STATUS = "removed"
    REJECTED_DECISION = "rejected"
    FLAGGED_DECISION = "flagged"
    CORRECTION_REQUESTED_DECISION = "correction_requested"
    RESTORED_DECISION = "restored"

    def __init__(self, db: Session) -> None:
        self._db = db
        self._listings = ListingRepository(db)
        self._assistant = AssistantRepository(db)
        self._search_alerts = SavedSearchAlertService(db)

    def list_pending_listings(self) -> list[ListingResponse]:
        return [
            ListingResponse.model_validate(listing)
            for listing in self._listings.list_pending_listings()
        ]

    def list_published_listings(self) -> list[ListingResponse]:
        candidates = self._listings.list_active_listings()
        latest_decisions = self._listings.get_latest_moderation_decisions(
            [listing.listing_id for listing in candidates]
        )
        return [
            ListingResponse.model_validate(listing)
            for listing in candidates
            if latest_decisions.get(listing.listing_id)
            in {self.APPROVED_DECISION, self.RESTORED_DECISION}
        ]

    def list_removed_listings(self) -> list[ListingResponse]:
        return [
            ListingResponse.model_validate(listing)
            for listing in self._listings.list_removed_listings()
        ]

    def get_moderation_history(
        self,
        listing_id: int,
    ) -> list[ListingModeration]:
        self._get_listing(listing_id)
        return self._listings.list_moderation_history(listing_id)

    def approve_listing(
        self,
        listing_id: int,
        admin_id: int,
        reason: str | None = None,
    ) -> ListingResponse:
        self._lock_publication(listing_id)
        listing = self._get_listing(listing_id)
        self._require_status(listing, self.PENDING_STATUS)
        try:
            TrustVerificationService(
                self._db,
            ).require_landlord_listing_verification(
                listing.landlord_id,
                listing_id,
            )
        except VerificationRequiredError as exc:
            raise ModerationStateError(str(exc)) from exc
        self._record_decision(
            listing,
            admin_id,
            self.APPROVED_DECISION,
            self._optional_reason(reason),
            self.ACTIVE_STATUS,
        )
        return ListingResponse.model_validate(listing)

    def reject_listing(
        self,
        listing_id: int,
        admin_id: int,
        reason: str,
    ) -> ListingResponse:
        listing = self._get_listing(listing_id)
        self._require_status(listing, self.PENDING_STATUS)
        self._record_decision(
            listing,
            admin_id,
            self.REJECTED_DECISION,
            self._required_reason(reason),
            self.DRAFT_STATUS,
        )
        return ListingResponse.model_validate(listing)

    def hide_listing(
        self,
        listing_id: int,
        admin_id: int,
        reason: str,
    ) -> ListingResponse:
        listing = self._get_listing(listing_id)
        self._require_status(listing, self.ACTIVE_STATUS)
        self._record_decision(
            listing,
            admin_id,
            self.FLAGGED_DECISION,
            self._required_reason(reason),
            self.REMOVED_STATUS,
        )
        return ListingResponse.model_validate(listing)

    def request_corrections(
        self,
        listing_id: int,
        admin_id: int,
        reason: str,
    ) -> ListingResponse:
        listing = self._get_listing(listing_id)
        if listing.status not in {self.PENDING_STATUS, self.ACTIVE_STATUS}:
            raise ModerationStateError(
                "Only pending or active listings can be returned for corrections.",
            )
        self._record_decision(
            listing,
            admin_id,
            self.CORRECTION_REQUESTED_DECISION,
            self._required_reason(reason),
            self.DRAFT_STATUS,
        )
        return ListingResponse.model_validate(listing)

    def restore_listing(
        self,
        listing_id: int,
        admin_id: int,
        reason: str,
    ) -> ListingResponse:
        self._lock_publication(listing_id)
        listing = self._get_listing(listing_id)
        self._require_status(listing, self.REMOVED_STATUS)
        try:
            TrustVerificationService(
                self._db,
            ).require_landlord_listing_verification(
                listing.landlord_id,
                listing_id,
            )
        except VerificationRequiredError as exc:
            raise ModerationStateError(str(exc)) from exc
        try:
            moderation = self._listings.add_moderation_decision(
                listing.listing_id,
                admin_id,
                self.RESTORED_DECISION,
                self._required_reason(reason),
            )
            listing.status = self.ACTIVE_STATUS
            self._search_alerts.notify_for_approved_listing(
                listing,
                moderation_id=moderation.moderation_id,
            )
            record_security_audit(
                self._db,
                actor_user_id=admin_id,
                actor_role="admin",
                action_type="listing.restored",
                resource_type="listing",
                resource_id=listing.listing_id,
                reason="Moderation decision is retained in listing history.",
                monitor_abuse=True,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return ListingResponse.model_validate(listing)

    def _lock_publication(self, listing_id: int) -> None:
        lock_listing_workflow(
            self._db, listing_id, ModerationStateError,
            missing=ModerationListingNotFoundError("Listing does not exist."),
        )

    def _get_listing(self, listing_id: int) -> Listing:
        listing = self._listings.get_by_id(listing_id)
        if listing is None:
            raise ModerationListingNotFoundError("Listing does not exist.")
        return listing

    @staticmethod
    def _require_status(listing: Listing, expected_status: str) -> None:
        if listing.status != expected_status:
            raise ModerationStateError(
                f"Only {expected_status} listings can be moderated this way.",
            )

    def _record_decision(
        self,
        listing: Listing,
        admin_id: int,
        decision: str,
        reason: str | None,
        new_status: str,
    ) -> None:
        try:
            moderation = self._listings.add_moderation_decision(
                listing.listing_id,
                admin_id,
                decision,
                reason,
            )
            listing.status = new_status
            record_security_audit(
                self._db,
                actor_user_id=admin_id,
                actor_role="admin",
                action_type=f"listing.{decision}",
                resource_type="listing",
                resource_id=listing.listing_id,
                reason="Moderation decision is retained in listing history.",
                monitor_abuse=True,
            )
            if decision in {
                self.APPROVED_DECISION,
                self.REJECTED_DECISION,
                self.CORRECTION_REQUESTED_DECISION,
            }:
                self._assistant.add_listing_moderation_notification(
                    listing.landlord_id,
                    listing.listing_id,
                    listing.title,
                    decision,
                    reason,
                )
            if decision == self.APPROVED_DECISION:
                self._search_alerts.notify_for_approved_listing(
                    listing,
                    moderation_id=moderation.moderation_id,
                )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    @staticmethod
    def _optional_reason(reason: str | None) -> str | None:
        if reason is None:
            return None
        normalized_reason = reason.strip()
        return normalized_reason or None

    @staticmethod
    def _required_reason(reason: str) -> str:
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise ModerationReasonRequiredError(
                "A reason is required for this moderation decision.",
            )
        return normalized_reason
