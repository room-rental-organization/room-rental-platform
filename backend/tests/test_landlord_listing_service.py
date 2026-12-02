import unittest
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock, patch

from sqlalchemy.exc import SQLAlchemyError
from pydantic import ValidationError

from app.models.amenity import Amenity
from app.models.listing import Listing, ListingPhoto
from app.schemas.landlord_listing import (
    ListingCreateRequest,
    ListingUpdateRequest,
)
from app.services.landlord_listing_service import (
    LandlordListingService,
    ListingAreaNotFoundError,
    ListingAmenityNotFoundError,
    ListingNotFoundError,
    ListingStateError,
)
from app.services.photo_storage import StoredPhoto
from app.services.trust_verification_service import VerificationRequiredError


class LandlordListingServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        monitor_patch.start()
        self.addCleanup(monitor_patch.stop)
        self.listings = Mock()
        self.areas = Mock()
        self.amenities = Mock()
        self.photo_storage = Mock()
        self.service = LandlordListingService(self.db, self.photo_storage)
        self.service._listings = self.listings
        self.service._areas = self.areas
        self.service._amenities = self.amenities
        self.areas.get_by_id.return_value = object()
        self.amenities.get_by_names.return_value = []

    @staticmethod
    def make_listing(
        *,
        listing_id: int = 12,
        landlord_id: int = 8,
        status: str = "draft",
    ) -> Listing:
        return Listing(
            listing_id=listing_id,
            landlord_id=landlord_id,
            area_id=3,
            title="A room",
            description="A room description",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="Test address",
            date_available=date(2026, 11, 1),
            status=status,
            created_at=datetime(2026, 10, 1),
            updated_at=datetime(2026, 10, 2),
            availability_status="available",
        )

    @staticmethod
    def create_request() -> ListingCreateRequest:
        return ListingCreateRequest(
            area_id=3,
            title="A room",
            description="A room description",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="Test address",
            date_available=date(2026, 11, 1),
        )

    def test_create_assigns_landlord_and_starts_as_draft(self) -> None:
        def add_listing(listing: Listing) -> Listing:
            listing.listing_id = 12
            listing.created_at = datetime(2026, 10, 1)
            listing.updated_at = datetime(2026, 10, 1)
            return listing

        self.listings.add.side_effect = add_listing

        result = self.service.create_listing(8, self.create_request())

        self.assertEqual(result.listing_id, 12)
        self.assertEqual(result.status, "draft")
        self.assertEqual(self.listings.add.call_args.args[0].landlord_id, 8)
        self.db.commit.assert_called_once()

    def test_create_rejects_unknown_area(self) -> None:
        self.areas.get_by_id.return_value = None

        with self.assertRaises(ListingAreaNotFoundError):
            self.service.create_listing(8, self.create_request())

        self.listings.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_create_rejects_partial_coordinates(self) -> None:
        payload = self.create_request().model_dump()
        payload["latitude"] = -26.2

        with self.assertRaises(ValidationError):
            ListingCreateRequest.model_validate(payload)

    def test_create_rejects_google_place_id_with_coordinates(self) -> None:
        payload = self.create_request().model_dump()
        payload.update(
            google_place_id="google-place-id",
            latitude=-26.2,
            longitude=28.0,
        )

        with self.assertRaises(ValidationError):
            ListingCreateRequest.model_validate(payload)

    def test_update_rejects_partial_coordinates(self) -> None:
        with self.assertRaises(ValidationError):
            ListingUpdateRequest(latitude=-26.2)

    def test_update_allows_clearing_both_coordinates(self) -> None:
        changes = ListingUpdateRequest(latitude=None, longitude=None)

        self.assertEqual(changes.model_dump(exclude_unset=True), {
            "latitude": None,
            "longitude": None,
        })

    def test_update_with_selected_address_and_coordinates_persists_location(
        self,
    ) -> None:
        listing = self.make_listing()
        listing.google_place_id = "legacy-place-id"
        self.listings.get_owned.return_value = listing

        result = self.service.update_listing(
            8,
            12,
            ListingUpdateRequest(
                address="Braamfontein, Johannesburg, South Africa",
                latitude=-26.2,
                longitude=28.0,
            ),
        )

        self.assertEqual(
            result.address,
            "Braamfontein, Johannesburg, South Africa",
        )
        self.assertIsNone(listing.google_place_id)
        self.assertEqual(result.latitude, -26.2)
        self.assertEqual(result.longitude, 28.0)

    def test_update_with_google_place_id_clears_stored_coordinates(self) -> None:
        listing = self.make_listing()
        listing.latitude = -26.2
        listing.longitude = 28.0
        self.listings.get_owned.return_value = listing

        result = self.service.update_listing(
            8,
            12,
            ListingUpdateRequest(google_place_id="google-place-id"),
        )

        self.assertEqual(result.google_place_id, "google-place-id")
        self.assertIsNone(result.latitude)
        self.assertIsNone(result.longitude)

    def test_create_assigns_selected_amenities(self) -> None:
        wifi = Amenity(amenity_id=1, name="Wi-Fi")
        self.amenities.get_by_names.return_value = [wifi]
        request = self.create_request().model_copy(
            update={"amenities": ["Wi-Fi"]},
        )

        def add_listing(listing: Listing) -> Listing:
            listing.listing_id = 12
            listing.created_at = datetime(2026, 10, 1)
            listing.updated_at = datetime(2026, 10, 1)
            return listing

        self.listings.add.side_effect = add_listing
        result = self.service.create_listing(8, request)

        self.assertEqual(result.amenities, ["Wi-Fi"])
        self.assertEqual(result.model_dump()["amenities"], ["Wi-Fi"])
        self.assertEqual(self.listings.add.call_args.args[0].amenities, [wifi])

    def test_create_rejects_unavailable_amenity(self) -> None:
        request = self.create_request().model_copy(
            update={"amenities": ["Wi-Fi"]},
        )

        with self.assertRaises(ListingAmenityNotFoundError):
            self.service.create_listing(8, request)

        self.listings.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_update_replaces_selected_amenities(self) -> None:
        wifi = Amenity(amenity_id=1, name="Wi-Fi")
        listing = self.make_listing()
        self.listings.get_owned.return_value = listing
        self.amenities.get_by_names.return_value = [wifi]

        result = self.service.update_listing(
            8,
            12,
            ListingUpdateRequest(amenities=["Wi-Fi"]),
        )

        self.assertEqual(result.amenities, ["Wi-Fi"])
        self.assertEqual(listing.amenities, [wifi])
        self.db.commit.assert_called_once()

    def test_update_resets_submitted_listing_to_draft(self) -> None:
        listing = self.make_listing(status="pending")
        self.listings.get_owned.return_value = listing

        result = self.service.update_listing(
            8,
            12,
            ListingUpdateRequest(title="Updated room"),
        )

        self.assertEqual(result.title, "Updated room")
        self.assertEqual(result.status, "draft")
        self.db.commit.assert_called_once()

    def test_update_rejects_listing_not_owned_by_landlord(self) -> None:
        self.listings.get_owned.return_value = None

        with self.assertRaises(ListingNotFoundError):
            self.service.update_listing(
                8,
                12,
                ListingUpdateRequest(title="Updated room"),
            )

        self.db.commit.assert_not_called()

    def test_update_rejects_closed_listing(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(status="closed")

        with self.assertRaises(ListingStateError):
            self.service.update_listing(
                8,
                12,
                ListingUpdateRequest(title="Updated room"),
            )

        self.db.commit.assert_not_called()

    def test_submit_moves_draft_to_pending(self) -> None:
        listing = self.make_listing()
        self.listings.get_owned.return_value = listing

        with patch(
            "app.services.landlord_listing_service.TrustVerificationService",
        ) as verification_service:
            result = self.service.submit_listing(8, 12)

        self.assertEqual(result.status, "pending")
        verification_service.return_value.require_landlord_listing_verification.assert_called_once_with(
            8,
            12,
        )
        self.db.commit.assert_called_once()

    def test_submit_requires_landlord_and_property_verification(self) -> None:
        self.listings.get_owned.return_value = self.make_listing()
        with patch(
            "app.services.landlord_listing_service.TrustVerificationService",
        ) as verification_service:
            verification_service.return_value.require_landlord_listing_verification.side_effect = (
                VerificationRequiredError("Property verification is required.")
            )

            with self.assertRaises(ListingStateError):
                self.service.submit_listing(8, 12)

        self.db.commit.assert_not_called()

    def test_submit_is_idempotent_for_pending_listing(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(
            status="pending",
        )

        result = self.service.submit_listing(8, 12)

        self.assertEqual(result.status, "pending")
        self.db.commit.assert_not_called()

    def test_submit_rejects_non_draft_listing(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(
            status="active",
        )

        with self.assertRaises(ListingStateError):
            self.service.submit_listing(8, 12)

        self.db.commit.assert_not_called()

    def test_withdraw_moves_listing_to_closed(self) -> None:
        listing = self.make_listing(status="active")
        self.listings.get_owned.return_value = listing

        result = self.service.withdraw_listing(8, 12)

        self.assertEqual(result.status, "closed")
        self.db.commit.assert_called_once()

    def test_withdraw_is_idempotent_for_closed_listing(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(
            status="closed",
        )

        result = self.service.withdraw_listing(8, 12)

        self.assertEqual(result.status, "closed")
        self.db.commit.assert_not_called()

    def test_update_availability_keeps_moderation_status_active(self) -> None:
        listing = self.make_listing(status="active")
        self.listings.get_owned.return_value = listing

        result = self.service.update_availability(8, 12, "reserved")

        self.assertEqual(result.status, "active")
        self.assertEqual(result.availability_status, "reserved")
        self.assertGreaterEqual(
            result.updated_at,
            datetime(2026, 10, 2),
        )
        self.db.commit.assert_called_once()

    def test_update_availability_rejects_non_active_listing(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(
            status="draft",
        )

        with self.assertRaises(ListingStateError):
            self.service.update_availability(8, 12, "occupied")

        self.db.commit.assert_not_called()

    def test_update_availability_rejects_listing_not_owned(self) -> None:
        self.listings.get_owned.return_value = None

        with self.assertRaises(ListingNotFoundError):
            self.service.update_availability(8, 12, "occupied")

        self.db.commit.assert_not_called()

    def test_photo_upload_resets_submitted_listing_to_draft(self) -> None:
        listing = self.make_listing(status="pending")
        self.listings.get_owned.return_value = listing
        self.photo_storage.upload.return_value = StoredPhoto(
            url="https://res.cloudinary.com/demo/image/upload/room.png",
            public_id="room-rental-platform/listings/room",
        )

        def add_photo(target: Listing, url: str) -> None:
            target.photos.append(
                ListingPhoto(
                    photo_id=5,
                    url=url,
                    uploaded_at=datetime(2026, 10, 1),
                )
            )

        self.listings.add_photo.side_effect = add_photo

        result = self.service.upload_photo(8, 12, BytesIO(b"image"))

        self.assertEqual(result.status, "draft")
        self.assertEqual(len(result.photos), 1)
        self.db.commit.assert_called_once()

    def test_photo_upload_cleans_up_cloudinary_asset_if_database_fails(
        self,
    ) -> None:
        self.listings.get_owned.return_value = self.make_listing()
        self.photo_storage.upload.return_value = StoredPhoto(
            url="https://res.cloudinary.com/demo/image/upload/room.png",
            public_id="room-rental-platform/listings/room",
        )
        self.db.commit.side_effect = SQLAlchemyError("database unavailable")

        with self.assertRaises(SQLAlchemyError):
            self.service.upload_photo(8, 12, BytesIO(b"image"))

        self.db.rollback.assert_called()
        self.photo_storage.delete.assert_called_once_with(
            "room-rental-platform/listings/room",
        )

    def test_closed_listing_cannot_receive_photo(self) -> None:
        self.listings.get_owned.return_value = self.make_listing(
            status="closed",
        )

        with self.assertRaises(ListingStateError):
            self.service.upload_photo(8, 12, BytesIO(b"image"))

        self.photo_storage.upload.assert_not_called()


if __name__ == "__main__":
    unittest.main()
