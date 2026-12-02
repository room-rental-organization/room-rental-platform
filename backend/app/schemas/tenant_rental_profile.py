from datetime import date, datetime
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
from app.schemas.area import AreaResponse
from app.schemas.landlord_listing import RoomType


ParticipationStatus = Literal["active", "paused", "inactive"]
AreaId = Annotated[int, Field(gt=0)]
Budget = Annotated[
    Decimal,
    Field(ge=0, max_digits=10, decimal_places=2),
]
ConsentVersion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=32),
]
CompletenessField = Literal[
    "preferred_locations",
    "maximum_budget",
    "expected_move_in_date",
]


class TenantRentalProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minimum_budget: Budget | None = None
    maximum_budget: Budget | None = None
    preferred_room_type: RoomType | None = None
    expected_move_in_date: date | None = None
    expected_duration_months: int | None = Field(default=None, ge=1, le=60)
    preferred_area_ids: list[AreaId] = Field(default_factory=list)
    required_amenities: list[AmenityName] = Field(
        default_factory=list,
        max_length=4,
    )

    @model_validator(mode="after")
    def validate_preferences(self) -> "TenantRentalProfileUpdateRequest":
        if (
            self.minimum_budget is not None
            and self.maximum_budget is not None
            and self.minimum_budget > self.maximum_budget
        ):
            raise ValueError(
                "minimum_budget must be less than or equal to maximum_budget.",
            )
        if (
            self.expected_move_in_date is not None
            and self.expected_move_in_date < date.today()
        ):
            raise ValueError("expected_move_in_date cannot be in the past.")
        if (
            len(set(self.preferred_area_ids)) != len(self.preferred_area_ids)
        ):
            raise ValueError("preferred_area_ids cannot contain duplicates.")
        if (
            len(set(self.required_amenities)) != len(self.required_amenities)
        ):
            raise ValueError("required_amenities cannot contain duplicates.")
        return self


class ReadyToMoveActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_accepted: bool
    consent_version: ConsentVersion


class TenantRentalProfileCompleteness(BaseModel):
    percentage: int = Field(ge=0, le=100)
    is_complete: bool
    missing_fields: list[CompletenessField]


class TenantRentalProfileResponse(BaseModel):
    profile_id: int
    minimum_budget: Decimal | None
    maximum_budget: Decimal | None
    preferred_room_type: RoomType | None
    expected_move_in_date: date | None
    expected_duration_months: int | None
    preferred_locations: list[AreaResponse]
    required_amenities: list[str]
    participation_status: ParticipationStatus
    consent_version: str | None
    consented_at: datetime | None
    completeness: TenantRentalProfileCompleteness
    created_at: datetime
    updated_at: datetime


class ReadyToMoveStatusResponse(BaseModel):
    participation_status: ParticipationStatus
    consent_version: str | None
    consented_at: datetime | None
    current_consent_version: str
    consent_is_current: bool


class ReadyToMoveDiscoveryProfile(BaseModel):
    preferred_locations: list[str]
    minimum_budget: Decimal | None
    maximum_budget: Decimal
    preferred_room_type: RoomType | None
    expected_move_in_date: date
    expected_duration_months: int | None
    required_amenities: list[AmenityName]


class ReadyToMoveDiscoveryPage(BaseModel):
    items: list[ReadyToMoveDiscoveryProfile]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    has_more: bool
