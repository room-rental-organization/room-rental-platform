from datetime import datetime
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.listing import Listing
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.saved_search import SavedSearch
from app.models.vacancy import Vacancy


class SavedSearchAlertService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def notify_for_approved_listing(
        self,
        listing: Listing,
        *,
        moderation_id: int | None = None,
    ) -> None:
        if listing.status != "active":
            return
        idempotency_suffix = (
            str(moderation_id) if moderation_id is not None else "listing"
        )
        self._db.add(
            NotificationOutboxEvent(
                event_key=f"listing-approved:{listing.listing_id}:{idempotency_suffix}",
                event_type="listing_approved",
                listing_id=listing.listing_id,
                status="pending",
            ),
        )

    def matching_tenant_ids(
        self,
        listing: Listing,
        *,
        event_created_at: datetime,
    ) -> list[int]:
        rent = Decimal(listing.monthly_rent)
        statement = (
            select(SavedSearch)
            .options(selectinload(SavedSearch.amenities))
            .where(
                SavedSearch.alerts_enabled.is_(True),
                SavedSearch.alerts_opted_in_at.is_not(None),
                SavedSearch.alerts_opted_in_at <= event_created_at,
                or_(
                    SavedSearch.minimum_rent.is_(None),
                    SavedSearch.minimum_rent <= rent,
                ),
                or_(
                    SavedSearch.maximum_rent.is_(None),
                    SavedSearch.maximum_rent >= rent,
                ),
                or_(
                    SavedSearch.room_type.is_(None),
                    SavedSearch.room_type == listing.room_type,
                ),
            )
        )
        matching_tenant_ids = {
            search.tenant_id
            for search in self._db.scalars(
                statement.execution_options(yield_per=100),
            ).yield_per(100)
            if self._matches(search, listing)
        }
        return sorted(matching_tenant_ids)

    def matching_search_ids_for_vacancy(
        self,
        vacancy: Vacancy,
        listing: Listing,
        *,
        event_created_at: datetime,
    ) -> list[int]:
        rent = Decimal(vacancy.monthly_rent)
        statement = (
            select(SavedSearch)
            .options(selectinload(SavedSearch.amenities))
            .where(
                SavedSearch.alerts_enabled.is_(True),
                SavedSearch.alerts_opted_in_at.is_not(None),
                SavedSearch.alerts_opted_in_at <= event_created_at,
                or_(
                    SavedSearch.minimum_rent.is_(None),
                    SavedSearch.minimum_rent <= rent,
                ),
                or_(
                    SavedSearch.maximum_rent.is_(None),
                    SavedSearch.maximum_rent >= rent,
                ),
                or_(
                    SavedSearch.room_type.is_(None),
                    SavedSearch.room_type == listing.room_type,
                ),
            )
        )
        return sorted(
            search.saved_search_id
            for search in self._db.scalars(
                statement.execution_options(yield_per=100),
            ).yield_per(100)
            if self._matches(search, listing, rent=rent)
        )

    @staticmethod
    def _matches(
        search: SavedSearch,
        listing: Listing,
        *,
        rent: Decimal | None = None,
    ) -> bool:
        rent = rent if rent is not None else Decimal(listing.monthly_rent)
        if search.minimum_rent is not None and rent < search.minimum_rent:
            return False
        if search.maximum_rent is not None and rent > search.maximum_rent:
            return False
        if search.room_type is not None and search.room_type != listing.room_type:
            return False
        if not set(search.amenity_names).issubset(listing.amenity_names):
            return False
        if search.location is None:
            return True

        location_parts = [
            part.strip().casefold()
            for part in search.location.split(",")
            if part.strip()
        ]
        return any(
            location_part in value.casefold()
            for value in (listing.address, listing.area.name)
            for location_part in location_parts
        )
