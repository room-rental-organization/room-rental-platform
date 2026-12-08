from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from app.schemas.vacancy_batch import VacancyPreparation

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)


MAX_INVENTORY_ID = 2**63 - 1
MAX_BULK_ROOMS = 30
InventoryId = Annotated[int, Field(strict=True, gt=0, le=MAX_INVENTORY_ID)]


def _normalize_key(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        if not value.isascii():
            raise ValueError("Use ASCII characters for the space key.")
        return value.lower()
    return value


def _trim_text(value: object) -> object:
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("Text cannot contain NUL characters.")
        return value.strip()
    return value


def _affirmative(value: object) -> object:
    if value is not True:
        raise ValueError("Explicit confirmation is required.")
    return value


InventoryName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=150),
    BeforeValidator(_trim_text),
]
PrivateAddress = Annotated[
    str,
    StringConstraints(min_length=1, max_length=255),
    BeforeValidator(_trim_text),
]
SpaceKey = Annotated[
    str,
    StringConstraints(min_length=1, max_length=64, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$"),
    BeforeValidator(_normalize_key),
]
Confirmation = Annotated[Literal[True], BeforeValidator(_affirmative)]


class PropertyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: InventoryName
    area_id: InventoryId | None = None
    private_address: PrivateAddress | None = None
    client_request_id: UUID


class PropertyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: InventoryName | None = None
    area_id: InventoryId | None = None
    private_address: PrivateAddress | None = None

    @field_validator("name")
    @classmethod
    def _name_cannot_be_cleared(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Name cannot be null.")
        return value

    @model_validator(mode="after")
    def _require_change(self) -> "PropertyUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one property field to update.")
        return self


class RentableSpaceDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: InventoryName
    space_key: SpaceKey
    client_request_id: UUID


class RentableSpaceCreate(RentableSpaceDeclaration):
    confirmed: Confirmation


class BulkRoomRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Confirmation
    rooms: list[RentableSpaceDeclaration] = Field(min_length=1, max_length=MAX_BULK_ROOMS)


class BulkRoomIssue(BaseModel):
    code: Literal[
        "duplicate_space_key", "duplicate_client_request_id", "space_key_conflict",
        "client_request_id_conflict", "mixed_replay", "registration_conflict",
    ]
    item_indices: list[int]
    message: str


class RentableSpaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: InventoryName


class MembershipConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    property_id: InventoryId
    space_key: SpaceKey
    confirmed: Confirmation


class ListingLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_id: InventoryId
    confirmed: Confirmation


class PropertyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    property_id: int
    name: str
    area_id: int | None
    private_address: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    row_version: int


class RentableSpaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rentable_space_id: int
    property_id: int | None
    name: str
    kind: Literal["unit"]
    space_key: str | None
    listing_id: int | None = None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    row_version: int

    @computed_field
    @property
    def membership_state(self) -> Literal["provisional", "confirmed"]:
        return "provisional" if self.property_id is None else "confirmed"


class BulkRoomRegistrationResponse(BaseModel):
    property_id: int
    requested_count: int
    created_count: int
    replayed_count: int
    rooms: list[RentableSpaceResponse]


RoomReconciliationReason = Literal[
    "provisional_membership",
    "property_unavailable",
    "active_room_under_archived_property",
    "legacy_listing_missing",
    "listing_ownership_mismatch",
    "filled_vacancy_missing_occupancy",
    "legacy_occupancy_unconfirmed",
    "archived_room_with_activity",
]


class ActiveRoomVacancy(BaseModel):
    vacancy_id: int
    status: Literal["upcoming", "open", "paused"]
    availability_date: date
    expires_at: datetime | None


class RoomRentalState(BaseModel):
    as_of_date: date
    listing_status: Literal["pending", "active", "taken", "expired", "removed", "draft", "closed"] | None
    listing_room_type: str | None = None
    listing_monthly_rent: Decimal | None = None
    active_vacancy: ActiveRoomVacancy | None
    current_occupancy: bool | None
    future_occupancy: bool | None
    reconciliation_required: bool
    reconciliation_reasons: list[RoomReconciliationReason]


class RentableSpaceReadResponse(RentableSpaceResponse):
    rental_state: RoomRentalState


class PropertyPage(BaseModel):
    items: list[PropertyResponse]
    next_cursor: int | None


class PropertySpaceCounts(BaseModel):
    active_managed_spaces: int
    spaces_with_open_vacancies: int
    spaces_with_current_occupancies: int


class PropertyWithSpaceCounts(PropertyResponse):
    space_counts: PropertySpaceCounts


class PropertyPageWithSpaceCounts(PropertyPage):
    items: list[PropertyWithSpaceCounts]


class RentableSpacePage(BaseModel):
    items: list[RentableSpaceReadResponse]
    next_cursor: int | None


class RentableSpacePreparationRead(RentableSpaceReadResponse):
    vacancy_preparation: VacancyPreparation


class RentableSpacePreparationPage(RentableSpacePage):
    items: list[RentableSpacePreparationRead]


class LifecycleConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Confirmation


class ArchiveBlocker(BaseModel):
    code: str
    message: str


class SpaceArchiveEligibility(BaseModel):
    eligible: bool
    blockers: list[ArchiveBlocker]


class InventorySummary(BaseModel):
    property_id: int | None = None
    active_properties: int
    archived_properties: int
    total_spaces: int
    active_managed_spaces: int
    archived_spaces: int
    provisional_spaces: int
    linked_spaces: int
    unlinked_spaces: int
    spaces_with_open_vacancies: int
    spaces_with_upcoming_vacancies: int
    spaces_with_paused_vacancies: int
    spaces_with_current_occupancies: int
    spaces_without_active_vacancy: int
    spaces_requiring_reconciliation: int


class InventoryPortfolioSummary(InventorySummary):
    unmapped_legacy_listings: int
    invalid_listing_links: int
    reconciliation_incomplete: bool
