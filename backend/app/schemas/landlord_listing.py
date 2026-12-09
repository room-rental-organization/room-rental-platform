from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.amenity import AmenityName
from app.schemas.inventory import InventoryId


ListingTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=150),
]
ListingDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
ListingAddress = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255),
]
RoomType = Literal[
    "single_room",
    "shared_room",
    "bachelor_flat",
    "self_contained",
]
AvailabilityStatus = Literal["available", "reserved", "occupied"]
MonthlyRent = Annotated[
    Decimal,
    Field(gt=0, max_digits=10, decimal_places=2),
]
DepositAmount = Annotated[
    Decimal,
    Field(ge=0, max_digits=10, decimal_places=2),
]


class ListingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area_id: int = Field(gt=0)
    title: ListingTitle
    description: ListingDescription
    room_type: RoomType
    monthly_rent: MonthlyRent
    deposit_amount: DepositAmount
    address: ListingAddress
    google_place_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
    )
    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )
    date_available: date
    amenities: list[AmenityName] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_coordinates(self) -> "ListingCreateRequest":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together.")
        if self.google_place_id is not None and self.latitude is not None:
            raise ValueError(
                "Google Place IDs cannot be stored with coordinates.",
            )
        return self


class LandlordListingCreateRequest(ListingCreateRequest):
    rentable_space_id: InventoryId | None = None
    rentable_space_version: InventoryId | None = None


class ListingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area_id: int | None = Field(default=None, gt=0)
    title: ListingTitle | None = None
    description: ListingDescription | None = None
    room_type: RoomType | None = None
    monthly_rent: MonthlyRent | None = None
    deposit_amount: DepositAmount | None = None
    address: ListingAddress | None = None
    google_place_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
    )
    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )
    date_available: date | None = None
    amenities: list[AmenityName] | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def validate_changes(self) -> "ListingUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one listing field to update.")
        coordinate_fields = {"latitude", "longitude"}
        supplied_coordinates = coordinate_fields & self.model_fields_set
        if supplied_coordinates and supplied_coordinates != coordinate_fields:
            raise ValueError("Latitude and longitude must be updated together.")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be provided together.")
        if self.google_place_id is not None and self.latitude is not None:
            raise ValueError(
                "Google Place IDs cannot be stored with coordinates.",
            )
        if any(
            getattr(self, field_name) is None
            and field_name
            not in coordinate_fields | {"google_place_id"}
            for field_name in self.model_fields_set
        ):
            raise ValueError("Listing fields cannot be null.")
        return self


class ListingAvailabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_status: AvailabilityStatus
