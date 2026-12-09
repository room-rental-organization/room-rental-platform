from collections.abc import Sequence
from datetime import datetime, timezone
import math

from app.core.config import get_settings
from app.models.listing import Listing
from app.services.rental_state_token import BUSINESS_ZONE
from app.repositories.listing_repository import ListingRepository
from app.schemas.listing import (
    PublicListingResponse,
)
from app.schemas.location import PublicListingLocationResponse
from app.services.google_places import GooglePlaces


class ListingService:
    PUBLISHED_STATUS = "active"
    APPROVED_DECISION = "approved"
    PUBLISHED_DECISIONS = frozenset({"approved", "restored"})

    def __init__(
        self,
        repository: ListingRepository,
        google_places: GooglePlaces | None = None,
    ) -> None:
        self._repository = repository
        self._google_places = google_places or GooglePlaces()

    def list_public_listings(
        self,
        *,
        center: tuple[float, float] | None = None,
        radius_km: int | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[PublicListingResponse]:
        if (center is None) != (radius_km is None):
            raise ValueError("A search center and radius must be provided together.")

        published_decisions = tuple(sorted(self.PUBLISHED_DECISIONS))
        if limit is None and offset == 0:
            approved_listings = self._repository.list_public_listings(
                published_decisions,
            )
        else:
            approved_listings = self._repository.list_public_listings(
                published_decisions,
                limit=limit + 1 if center is None and limit is not None else None,
                offset=offset if center is None else 0,
            )
        if center is not None and radius_km is not None:
            results = self._list_within_radius(
                approved_listings,
                center,
                radius_km,
            )
            if limit is not None:
                return results[offset : offset + limit + 1]
            return results[offset:]

        return [self._to_public_response(listing) for listing in approved_listings]

    def _list_within_radius(
        self,
        listings: Sequence[Listing],
        center: tuple[float, float],
        radius_km: int,
    ) -> list[PublicListingResponse]:
        results: list[PublicListingResponse] = []
        for listing in listings:
            location = self._get_listing_coordinates(listing)
            if location is None or not self._is_location_within_radius(
                location,
                center,
                radius_km,
            ):
                continue
            results.append(
                self._to_public_response(listing, resolved_location=location),
            )
        return results

    def _get_listing_coordinates(
        self,
        listing: Listing,
    ) -> tuple[float, float] | None:
        if listing.latitude is not None and listing.longitude is not None:
            return listing.latitude, listing.longitude
        if listing.google_place_id:
            return self._google_places.get_location(listing.google_place_id)
        return None

    @staticmethod
    def _is_location_within_radius(
        location: tuple[float, float],
        center: tuple[float, float],
        radius_km: int,
    ) -> bool:
        latitude, longitude = location
        center_latitude, center_longitude = center
        latitude_difference = math.radians(latitude - center_latitude)
        longitude_difference = math.radians(longitude - center_longitude)
        haversine = (
            math.sin(latitude_difference / 2) ** 2
            + math.cos(math.radians(center_latitude))
            * math.cos(math.radians(latitude))
            * math.sin(longitude_difference / 2) ** 2
        )
        distance_km = 2 * 6371 * math.asin(math.sqrt(min(1.0, haversine)))
        return distance_km <= radius_km

    def get_public_listing(
        self,
        listing_id: int,
    ) -> PublicListingResponse | None:
        listing = self._get_published_listing(listing_id)
        return self._to_public_response(listing) if listing is not None else None

    def get_public_listing_location(
        self,
        listing_id: int,
    ) -> PublicListingLocationResponse | None:
        listing = self._get_published_listing(listing_id)
        if listing is None:
            return None

        if listing.latitude is not None and listing.longitude is not None:
            latitude, longitude = listing.latitude, listing.longitude
        elif listing.google_place_id:
            latitude, longitude = self._google_places.get_location(
                listing.google_place_id,
            )
        else:
            return None

        return PublicListingLocationResponse(
            approximate_latitude=round(latitude, 2),
            approximate_longitude=round(longitude, 2),
        )

    def _get_published_listing(self, listing_id: int) -> Listing | None:
        if get_settings().strict_publication_enabled:
            return self._repository.get_strict_public_listing(listing_id, tuple(self.PUBLISHED_DECISIONS), datetime.now(timezone.utc))
        listing = self._repository.get_public_by_id(listing_id)
        if listing is not None and self._is_published(listing) and self._repository.get_latest_moderation_decisions(
            [listing.listing_id],
        ).get(listing.listing_id) in self.PUBLISHED_DECISIONS:
            listing.public_opening_date = self._open_episode_date(listing)
            return listing
        return None

    @staticmethod
    def _open_episode_date(listing: Listing):
        now = datetime.now(timezone.utc)
        for vacancy in getattr(listing, "vacancies", []):
            expires_at = getattr(vacancy, "expires_at", None)
            if expires_at is not None and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if vacancy.status == "open" and (expires_at is None or expires_at > now):
                return getattr(vacancy, "availability_date", None)
        return None

    @classmethod
    def _is_published(cls, listing: Listing) -> bool:
        listing_is_published = (
            listing.status == cls.PUBLISHED_STATUS
            and listing.availability_status == "available"
        )
        if not listing_is_published:
            return False

        vacancies = getattr(listing, "vacancies", [])
        if not vacancies:
            return True
        return cls._open_episode_date(listing) is not None

    @staticmethod
    def _to_public_response(
        listing: Listing,
        *,
        resolved_location: tuple[float, float] | None = None,
    ) -> PublicListingResponse:
        response = PublicListingResponse.model_validate(listing)
        opening = getattr(listing, "public_opening_date", None)
        effective = opening or response.date_available
        response = response.model_copy(update={
            **({"address": response.area_name or "Locality unavailable"} if getattr(listing, "public_strict_cohort", False) else {}),
            "effective_availability_date": effective,
            "availability_source": "vacancy" if opening else "legacy_advertisement",
            "public_availability_state": "available_now" if effective <= datetime.now(BUSINESS_ZONE).date() else "available_from",
        })
        if resolved_location is not None:
            latitude, longitude = resolved_location
            return response.model_copy(
                update={
                    "has_map_location": True,
                    "approximate_latitude": round(latitude, 2),
                    "approximate_longitude": round(longitude, 2),
                },
            )
        if listing.latitude is None or listing.longitude is None:
            return response.model_copy(
                update={"has_map_location": bool(listing.google_place_id)},
            )

        return response.model_copy(
            update={
                "has_map_location": True,
                "approximate_latitude": round(listing.latitude, 2),
                "approximate_longitude": round(listing.longitude, 2),
            },
        )
