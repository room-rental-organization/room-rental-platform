from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, model_validator

Id = Annotated[StrictInt, Field(gt=0, le=2**63 - 1)]
Money = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]


def _calendar_date(value) -> date:
    if type(value) is date:
        return value
    if isinstance(value, str) and len(value) == 10:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("Expected an ISO calendar date")


CalendarDate = Annotated[date, BeforeValidator(_calendar_date)]


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_date: CalendarDate
    monthly_rent: Money


class Overrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_date: CalendarDate | None = None
    monthly_rent: Money | None = None

    @model_validator(mode="after")
    def reject_null_overrides(self):
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Overrides cannot be null")
        return self


class VacancyTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rentable_space_id: Id
    listing_id: Id
    expected_room_version: Id
    expected_rental_state: str = Field(min_length=1, max_length=512)
    overrides: Overrides = Field(default_factory=Overrides)


def _require_confirmation(value):
    if value is not True:
        raise ValueError("Explicit confirmation is required")
    return value


class BulkVacancyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: UUID
    confirmed: Annotated[Literal[True], BeforeValidator(_require_confirmation)]
    defaults: Terms
    targets: list[VacancyTarget] = Field(min_length=1, max_length=10)


class VacancyBatchIssue(BaseModel):
    code: str
    item_indices: list[int]
    field: str | None = None


class VacancyMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rentable_space_id: Id
    listing_id: Id
    vacancy_id: Id
    initial_status: Literal["upcoming"]


VacancyMappings = Annotated[list[VacancyMapping], Field(min_length=1, max_length=10)]


class BulkVacancyResponse(BaseModel):
    property_id: int
    client_request_id: UUID
    outcome: Literal["created", "replayed"]
    requested_count: int
    created_count: int
    replayed_count: int
    vacancies: VacancyMappings


class PreparationVacancy(BaseModel):
    vacancy_id: int
    status: Literal["upcoming", "open", "paused"]
    availability_date: date
    expires_at: datetime | None


class VacancyPreparation(BaseModel):
    rentable_space_id: int
    listing_id: int | None
    room_version: int
    as_of_date: date
    eligible: bool
    reasons: list[str]
    publication_gate: bool
    active_vacancy: PreparationVacancy | None
    current_occupancy: bool | None
    future_occupancy: bool | None
    earliest_availability_date: date | None
    legacy_visibility_impact: bool
    reviewed_rental_state: str | None
