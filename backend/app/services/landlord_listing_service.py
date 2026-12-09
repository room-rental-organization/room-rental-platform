import logging
from datetime import datetime
from typing import BinaryIO

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import get_settings
from app.models.amenity import Amenity
from app.models.inventory import RentableSpace
from app.models.listing import Listing
from app.repositories.amenity_repository import AmenityRepository
from app.repositories.area_repository import AreaRepository
from app.repositories.listing_repository import ListingRepository
from app.schemas.landlord_listing import (
    AvailabilityStatus,
    ListingCreateRequest,
    ListingUpdateRequest,
)
from app.schemas.listing import LandlordListingResponse
from app.services.inventory_workflow_guard import lock_listing_workflow
from app.services.inventory_service import (
    InventoryConflictError,
    InventoryNotFoundError,
    InventoryStaleVersionError,
    InventoryService,
    is_listing_space_conflict,
)
from app.services.photo_storage import (
    CloudinaryPhotoStorage,
    PhotoStorageError,
)
from app.services.security_audit_service import record_security_audit
from app.services.trust_verification_service import (
    TrustVerificationService,
    VerificationRequiredError,
)


logger = logging.getLogger(__name__)


class ListingNotFoundError(Exception):
    pass


class ListingAreaNotFoundError(Exception):
    pass


class ListingAmenityNotFoundError(Exception):
    pass


class ListingStateError(Exception):
    pass


class LandlordListingService:
    DRAFT_STATUS = "draft"
    PENDING_STATUS = "pending"
    ACTIVE_STATUS = "active"
    CLOSED_STATUS = "closed"

    def __init__(
        self,
        db: Session,
        photo_storage: CloudinaryPhotoStorage | None = None,
    ) -> None:
        self._db = db
        self._listings = ListingRepository(db)
        self._areas = AreaRepository(db)
        self._amenities = AmenityRepository(db)
        self._photo_storage = photo_storage or CloudinaryPhotoStorage()

    def list_for_landlord(
        self,
        landlord_id: int,
    ) -> list[LandlordListingResponse]:
        return [
            LandlordListingResponse.model_validate(listing)
            for listing in self._listings.list_for_landlord(landlord_id)
        ]

    def create_listing(
        self,
        landlord_id: int,
        changes: ListingCreateRequest,
        *,
        commit: bool = True,
        rentable_space_id: int | None = None,
        expected_version: int | None = None,
    ) -> LandlordListingResponse:
        if rentable_space_id is None and get_settings().strict_publication_enabled:
            raise InventoryConflictError("Choose a confirmed room before preparing an advertisement.")
        self._require_area(changes.area_id)
        amenities = self._get_amenities(changes.amenities)
        try:
            space = None
            if rentable_space_id is not None:
                space = InventoryService(self._db).lock_unlinked_space_for_listing(
                    landlord_id, rentable_space_id, expected_version=expected_version,
                )

            listing = self._insert_draft(landlord_id, changes, amenities, space)
            if commit:
                self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            if rentable_space_id is not None and is_listing_space_conflict(exc):
                raise InventoryConflictError("This rentable space already has a canonical listing.") from None
            raise
        except StaleDataError:
            self._db.rollback()
            if rentable_space_id is not None:
                raise InventoryConflictError("Rentable space changed. Refresh and retry.") from None
            raise
        except (InventoryConflictError, InventoryNotFoundError, InventoryStaleVersionError, SQLAlchemyError):
            self._db.rollback()
            raise

        return LandlordListingResponse.model_validate(listing)

    def stage_locked_room_draft(self, space: RentableSpace, changes: ListingCreateRequest) -> int:
        """Stage a draft for a room locked and checked by the owning batch transaction."""
        self._require_area(changes.area_id)
        amenities = self._get_amenities(changes.amenities)
        return self._insert_draft(space.landlord_id, changes, amenities, space).listing_id

    def _insert_draft(
        self, landlord_id: int, changes: ListingCreateRequest, amenities: list[Amenity], space: RentableSpace | None,
    ) -> Listing:
        listing = Listing(
            landlord_id=landlord_id,
            rentable_space_id=None if space is None else space.rentable_space_id,
            status=self.DRAFT_STATUS,
            availability_status="available",
            **changes.model_dump(exclude={"amenities", "rentable_space_id"}),
            amenities=amenities,
        )
        self._listings.add(listing)
        record_security_audit(
            self._db,
            actor_user_id=landlord_id,
            actor_role="landlord",
            action_type="listing.created",
            resource_type="listing",
            resource_id=listing.listing_id,
            monitor_abuse=True,
        )
        if space is not None:
            InventoryService(self._db).record_listing_link(space)
            self._db.flush()
        return listing

    def update_listing(
        self,
        landlord_id: int,
        listing_id: int,
        changes: ListingUpdateRequest,
    ) -> LandlordListingResponse:
        listing = self._get_owned(landlord_id, listing_id)
        if listing.status == self.CLOSED_STATUS:
            raise ListingStateError("Closed listings cannot be edited.")

        updates = changes.model_dump(exclude_unset=True)
        if "area_id" in updates:
            self._require_area(updates["area_id"])
        if "amenities" in updates:
            updates["amenities"] = self._get_amenities(updates["amenities"])
        if updates.get("google_place_id") is not None:
            updates["latitude"] = None
            updates["longitude"] = None
        elif {"latitude", "longitude"} & updates.keys():
            updates["google_place_id"] = None
        for field_name, value in updates.items():
            setattr(listing, field_name, value)
        if listing.status in {self.PENDING_STATUS, self.ACTIVE_STATUS}:
            listing.status = self.DRAFT_STATUS

        record_security_audit(
            self._db,
            actor_user_id=landlord_id,
            actor_role="landlord",
            action_type="listing.updated",
            resource_type="listing",
            resource_id=listing.listing_id,
            reason="Listing information changed.",
            monitor_abuse=True,
        )
        self._commit()
        return LandlordListingResponse.model_validate(listing)

    def submit_listing(
        self,
        landlord_id: int,
        listing_id: int,
    ) -> LandlordListingResponse:
        lock_listing_workflow(
            self._db, listing_id, ListingStateError, landlord_id=landlord_id,
            missing=ListingNotFoundError("Listing does not exist."),
        )
        listing = self._get_owned(landlord_id, listing_id)
        if listing.status == self.PENDING_STATUS:
            return LandlordListingResponse.model_validate(listing)
        if listing.status != self.DRAFT_STATUS:
            raise ListingStateError(
                "Only draft listings can be submitted for review.",
            )
        try:
            TrustVerificationService(
                self._db,
            ).require_landlord_listing_verification(landlord_id, listing_id)
        except VerificationRequiredError as exc:
            raise ListingStateError(str(exc)) from exc

        listing.status = self.PENDING_STATUS
        self._commit()
        return LandlordListingResponse.model_validate(listing)

    def withdraw_listing(
        self,
        landlord_id: int,
        listing_id: int,
    ) -> LandlordListingResponse:
        listing = self._get_owned(landlord_id, listing_id)
        if listing.status != self.CLOSED_STATUS:
            listing.status = self.CLOSED_STATUS
            self._commit()
        return LandlordListingResponse.model_validate(listing)

    def update_availability(
        self,
        landlord_id: int,
        listing_id: int,
        availability_status: AvailabilityStatus,
    ) -> LandlordListingResponse:
        lock_listing_workflow(
            self._db, listing_id, ListingStateError, landlord_id=landlord_id,
            missing=ListingNotFoundError("Listing does not exist."),
        )
        listing = self._get_owned(landlord_id, listing_id)
        if listing.status != self.ACTIVE_STATUS:
            raise ListingStateError(
                "Only approved active listings can change availability.",
            )

        listing.availability_status = availability_status
        listing.updated_at = datetime.now()
        self._commit()
        return LandlordListingResponse.model_validate(listing)

    def upload_photo(
        self,
        landlord_id: int,
        listing_id: int,
        image: BinaryIO,
    ) -> LandlordListingResponse:
        listing = self._get_owned(landlord_id, listing_id)
        if listing.status == self.CLOSED_STATUS:
            raise ListingStateError("Closed listings cannot be changed.")

        stored_photo = self._photo_storage.upload(image)
        try:
            self._listings.add_photo(listing, stored_photo.url)
            if listing.status in {self.PENDING_STATUS, self.ACTIVE_STATUS}:
                listing.status = self.DRAFT_STATUS
        except SQLAlchemyError:
            self._db.rollback()
            self._cleanup_uploaded_photo(stored_photo.public_id)
            raise

        try:
            self._commit()
        except SQLAlchemyError:
            self._cleanup_uploaded_photo(stored_photo.public_id)
            raise

        return LandlordListingResponse.model_validate(listing)

    def _get_owned(self, landlord_id: int, listing_id: int) -> Listing:
        listing = self._listings.get_owned(listing_id, landlord_id)
        if listing is None:
            raise ListingNotFoundError("Listing does not exist.")
        return listing

    def _require_area(self, area_id: int) -> None:
        if self._areas.get_by_id(area_id) is None:
            raise ListingAreaNotFoundError("Area does not exist.")

    def _get_amenities(self, names: list[str]) -> list[Amenity]:
        amenities = self._amenities.get_by_names(names)
        if {amenity.name for amenity in amenities} != set(names):
            raise ListingAmenityNotFoundError(
                "One or more selected amenities are unavailable.",
            )
        return amenities

    def _commit(self) -> None:
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    def _cleanup_uploaded_photo(self, public_id: str) -> None:
        try:
            self._photo_storage.delete(public_id)
        except PhotoStorageError:
            logger.exception(
                "Failed to clean up an uploaded photo after database error",
            )
