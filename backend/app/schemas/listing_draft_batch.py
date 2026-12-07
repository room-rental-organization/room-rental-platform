from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.amenity import AmenityName
from app.schemas.inventory import Confirmation, InventoryId
from app.schemas.landlord_listing import (
    DepositAmount, ListingAddress, ListingDescription, ListingTitle, MonthlyRent, RoomType,
)


MAX_BULK_DRAFTS = 10


class SharedDraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: ListingDescription | None = None
    room_type: RoomType | None = None
    monthly_rent: MonthlyRent | None = None
    deposit_amount: DepositAmount | None = None
    amenities: list[AmenityName] | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def reject_null_shared_fields(self):
        if any(getattr(self, name) is None for name in SharedDraftFields.model_fields.keys() & self.model_fields_set):
            raise ValueError("Shared advertisement fields cannot be null.")
        return self


class DraftTargetDetails(SharedDraftFields):
    title: ListingTitle
    area_id: InventoryId
    address: ListingAddress
    date_available: date
    google_place_id: str | None = Field(default=None, min_length=1, max_length=512)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)


class DraftTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rentable_space_id: InventoryId
    expected_room_version: InventoryId
    details: DraftTargetDetails


class BulkListingDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Confirmation
    client_request_id: UUID
    defaults: SharedDraftFields = Field(default_factory=SharedDraftFields)
    targets: list[DraftTarget] = Field(min_length=1, max_length=MAX_BULK_DRAFTS)


class DraftMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rentable_space_id: InventoryId
    listing_id: InventoryId


DraftReceiptResult = Annotated[list[DraftMapping], Field(min_length=1, max_length=MAX_BULK_DRAFTS)]


class DraftCreationRecord(DraftMapping):
    initial_status: Literal["draft"] = "draft"


class BulkListingDraftResponse(BaseModel):
    property_id: InventoryId
    client_request_id: UUID
    outcome: Literal["created", "replayed"]
    requested_count: int
    created_count: int
    replayed_count: int
    drafts: list[DraftCreationRecord] = Field(min_length=1, max_length=MAX_BULK_DRAFTS)


class DraftBatchIssue(BaseModel):
    code: str
    item_indices: list[int]
    field: str | None = None

