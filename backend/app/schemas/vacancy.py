from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


VacancyStatus = Literal[
    "upcoming",
    "open",
    "paused",
    "filled",
    "cancelled",
    "expired",
]
VacancyMonthlyRent = Decimal


class VacancyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_date: date
    monthly_rent: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> "VacancyCreateRequest":
        if (
            self.expires_at is not None
            and self.expires_at.date() < self.availability_date
        ):
            raise ValueError(
                "Expiration must not be earlier than the availability date.",
            )
        return self


class VacancyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_date: date | None = None
    monthly_rent: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> "VacancyUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one vacancy field to update.")
        if any(
            getattr(self, field_name) is None
            and field_name != "expires_at"
            for field_name in self.model_fields_set
        ):
            raise ValueError("Vacancy fields cannot be null.")
        if (
            self.availability_date is not None
            and self.expires_at is not None
            and self.expires_at.date() < self.availability_date
        ):
            raise ValueError(
                "Expiration must not be earlier than the availability date.",
            )
        return self


class VacancyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    vacancy_id: int
    listing_id: int
    availability_date: date
    monthly_rent: Decimal = Field(max_digits=10, decimal_places=2)
    status: VacancyStatus
    expires_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class VacancySummaryResponse(BaseModel):
    total_vacancies: int = Field(ge=0)
    upcoming: int = Field(ge=0)
    open: int = Field(ge=0)
    paused: int = Field(ge=0)
    filled: int = Field(ge=0)
    cancelled: int = Field(ge=0)
    expired: int = Field(ge=0)


class VacancyLifecycleEventResponse(BaseModel):
    event_id: int
    vacancy_id: int
    event_type: Literal[
        "created",
        "opened",
        "paused",
        "resumed",
        "updated",
        "filled",
        "cancelled",
        "expired",
    ]
    previous_status: VacancyStatus | None
    new_status: VacancyStatus
    actor_type: Literal["user", "system"]
    actor_user_id: int | None
    actor_name: str | None
    occurred_at: datetime
    event_metadata: dict[str, object] | None


class VacancyCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: int = Field(gt=0)
    move_in_date: date
    lead_id: int | None = Field(default=None, gt=0)


class OccupancyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    occupancy_id: int
    vacancy_id: int
    listing_id: int
    tenant_id: int
    move_in_date: date
    move_out_date: date | None
    monthly_rent: Decimal = Field(max_digits=10, decimal_places=2)
    created_at: datetime
    updated_at: datetime


class VacancyCompletionResponse(BaseModel):
    vacancy: VacancyResponse
    occupancy: OccupancyResponse
    closed_enquiry_count: int = Field(ge=0)
    unsuccessful_lead_count: int = Field(ge=0)
    unlinked_enquiry_count: int = Field(ge=0)
