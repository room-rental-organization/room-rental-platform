from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.landlord_listing import RoomType
from app.schemas.tenant_rental_profile import AmenityName
from app.schemas.trust_verification import (
    PublicListingTrustIndicators,
    PublicTenantTrustIndicators,
)


MatchCriterion = Literal[
    "location",
    "budget",
    "accommodation_type",
    "move_in_date",
]


class VacancyMatchCriterion(BaseModel):
    criterion: MatchCriterion
    points_awarded: Decimal = Field(ge=0, max_digits=5, decimal_places=2)
    maximum_points: int = Field(ge=0)
    explanation: str


class VacancyMatchProfile(BaseModel):
    preferred_locations: list[str]
    minimum_budget: Decimal | None
    maximum_budget: Decimal
    preferred_room_type: RoomType | None
    expected_move_in_date: date
    expected_duration_months: int | None
    required_amenities: list[AmenityName]


class VacancyMatch(BaseModel):
    compatibility_score: Decimal = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    profile: VacancyMatchProfile
    tenant_trust: PublicTenantTrustIndicators | None = None
    eligibility_explanations: list[str]
    criteria: list[VacancyMatchCriterion]


class VacancyMatchPage(BaseModel):
    items: list[VacancyMatch]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    has_more: bool


class TenantVacancyMatch(BaseModel):
    match_exposure_id: int
    match_review: str | None = None
    vacancy_id: int
    listing_id: int
    room_title: str
    area_name: str
    monthly_rent: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    availability_date: date
    room_type: RoomType
    vacancy_status: Literal["open"]
    listing_updated_at: datetime
    vacancy_updated_at: datetime
    landlord_trust: PublicListingTrustIndicators
    compatibility_score: Decimal = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    criteria: list[VacancyMatchCriterion]
    eligibility_explanations: list[str]


class TenantVacancyMatchPage(BaseModel):
    items: list[TenantVacancyMatch]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    has_more: bool
