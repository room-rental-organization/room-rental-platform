"""Bounded public catalogue search over the canonical visibility predicate."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import math
from typing import Literal

import jwt
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import Numeric, cast, func, select, tuple_
from sqlalchemy.orm import Session

from app.core.security import _get_jwt_secret
from app.models.amenity import Amenity, listing_amenities
from app.models.area import Area
from app.models.listing import Listing
from app.repositories.listing_repository import ListingRepository
from app.schemas.listing import PublicListingResponse
from app.services.listing_service import ListingService


class CatalogueSearch(BaseModel):
    locality: str | None = Field(default=None, max_length=150)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    radius_km: int | None = None
    min_rent: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    max_rent: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    room_type: Literal["single_room", "shared_room", "bachelor_flat", "self_contained"] | None = None
    amenities: list[str] = Field(default_factory=list, max_length=10)
    available_by: date | None = None
    sort: Literal["newest", "rent_asc", "rent_desc"] = "newest"
    limit: int = Field(default=24, ge=1, le=50)
    cursor: str | None = Field(default=None, max_length=1000)

    @field_validator("locality")
    @classmethod
    def normalize_locality(cls, value):
        return (value.strip().lower() or None) if value else None

    @field_validator("amenities")
    @classmethod
    def normalize_amenities(cls, values):
        normalized = sorted({item.strip().lower() for item in values})
        if any(not item or len(item) > 100 or "\x00" in item for item in normalized):
            raise ValueError("Invalid amenity filter.")
        return normalized

    @model_validator(mode="after")
    def validate_range(self):
        if self.radius_km is not None and self.radius_km not in {5, 10}:
            raise ValueError("The search radius must be 5 or 10 km.")
        radius_parts = (self.latitude, self.longitude, self.radius_km)
        if any(part is not None for part in radius_parts) and any(part is None for part in radius_parts):
            raise ValueError("A complete search centre and radius are required.")
        if self.min_rent is not None and self.max_rent is not None and self.min_rent > self.max_rent:
            raise ValueError("Minimum rent must not exceed maximum rent.")
        return self


class CataloguePage(BaseModel):
    items: list[PublicListingResponse]
    next_cursor: str | None
    has_more: bool
    radius_scope: Literal["published_approximate_coordinates"] | None = None


class InvalidCatalogueCursor(Exception):
    pass


_CURSOR_AUDIENCE = "marketplace-catalogue-v1"


def _filter_digest(filters: CatalogueSearch) -> str:
    values = filters.model_dump(mode="json", exclude={"cursor", "limit"})
    for key in ("min_rent", "max_rent"):
        value = getattr(filters, key)
        if value is not None:
            values[key] = str(value.quantize(Decimal("0.01")))
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _after_cursor(filters: CatalogueSearch, fingerprint: str):
    try:
        payload = jwt.decode(filters.cursor, _get_jwt_secret(), algorithms=["HS256"], audience=_CURSOR_AUDIENCE,
                             options={"require": ["exp", "aud", "listing_id", "sort_key", "filter"]})
        identifier = payload["listing_id"]
        if payload["filter"] != fingerprint or type(identifier) is not int or identifier <= 0:
            raise InvalidCatalogueCursor
        key = datetime.fromisoformat(payload["sort_key"]) if filters.sort == "newest" else Decimal(payload["sort_key"])
        return key, identifier
    except (jwt.InvalidTokenError, TypeError, ValueError, ArithmeticError):
        raise InvalidCatalogueCursor from None


def search_catalogue(db: Session, filters: CatalogueSearch) -> CataloguePage:
    repository = ListingRepository(db)
    now = datetime.now(timezone.utc)
    statement = repository.public_statement(tuple(ListingService.PUBLISHED_DECISIONS), now)
    if filters.locality:
        statement = statement.where(select(Area.area_id).where(
            Area.area_id == Listing.area_id, func.lower(Area.name).contains(filters.locality, autoescape=True),
        ).exists())
    if filters.radius_km is not None:
        # Query only coordinates already eligible for publication at the same precision.
        # Using exact private values for membership tests would leak them through repeated queries.
        latitude = func.round(cast(Listing.latitude, Numeric), 2)
        longitude = func.round(cast(Listing.longitude, Numeric), 2)
        distance = (
            func.power(func.sin(func.radians(latitude - filters.latitude) / 2), 2)
            + math.cos(math.radians(filters.latitude)) * func.cos(func.radians(latitude))
            * func.power(func.sin(func.radians(longitude - filters.longitude) / 2), 2)
        )
        threshold = math.sin(filters.radius_km / (2 * 6371)) ** 2
        statement = statement.where(Listing.latitude.is_not(None), Listing.longitude.is_not(None), distance <= threshold)
    if filters.min_rent is not None:
        statement = statement.where(Listing.monthly_rent >= filters.min_rent)
    if filters.max_rent is not None:
        statement = statement.where(Listing.monthly_rent <= filters.max_rent)
    if filters.room_type is not None:
        statement = statement.where(Listing.room_type == filters.room_type)
    for amenity in filters.amenities:
        statement = statement.where(select(listing_amenities.c.amenity_id).join(
            Amenity, Amenity.amenity_id == listing_amenities.c.amenity_id,
        ).where(listing_amenities.c.listing_id == Listing.listing_id, func.lower(Amenity.name) == amenity).exists())
    if filters.available_by is not None:
        statement = statement.where(func.coalesce(repository.public_opening_date(now), Listing.date_available) <= filters.available_by)

    sort_column = Listing.created_at if filters.sort == "newest" else Listing.monthly_rent
    ascending = filters.sort == "rent_asc"
    fingerprint = _filter_digest(filters)
    if filters.cursor:
        bound = _after_cursor(filters, fingerprint)
        order_key = tuple_(sort_column, Listing.listing_id)
        statement = statement.where(order_key > tuple_(*bound) if ascending else order_key < tuple_(*bound))
    keys = (sort_column, Listing.listing_id)
    statement = statement.order_by(*(key.asc() if ascending else key.desc() for key in keys))
    entries = list(db.scalars(statement.limit(filters.limit + 1)))
    has_more = len(entries) > filters.limit
    visible = entries[:filters.limit]
    cursor = None
    if has_more:
        last = visible[-1]
        cursor = jwt.encode({
            "aud": _CURSOR_AUDIENCE, "exp": now + timedelta(minutes=30),
            "filter": fingerprint, "listing_id": last.listing_id,
            "sort_key": last.created_at.isoformat() if filters.sort == "newest" else str(last.monthly_rent),
        }, _get_jwt_secret(), algorithm="HS256")
    return CataloguePage(
        items=[ListingService._to_public_response(item) for item in visible], next_cursor=cursor,
        has_more=has_more, radius_scope="published_approximate_coordinates" if filters.radius_km is not None else None,
    )
