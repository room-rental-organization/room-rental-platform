from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.marketplace_analytics import AnalyticsGrain


TenantJourneyMeasurement = Literal[
    "event_cohort",
    "current_snapshot",
    "unavailable",
]


class TenantJourneyPeriod(BaseModel):
    start_date: date
    end_date: date
    start_at: datetime
    end_at_exclusive: datetime
    grain: AnalyticsGrain
    as_of: datetime


class TenantJourneyCounts(BaseModel):
    tenant_registrations: int
    rental_profiles_created: int
    currently_complete_profiles: int
    ready_to_move_activations: int
    discovered_vacancies: int
    vacancy_detail_views: int | None
    saved_listing_records: int
    saved_vacancy_events: int | None
    enquiries: int
    viewings_arranged: int
    successful_rental_outcomes: int


class TenantJourneyConversion(BaseModel):
    numerator: int | None
    denominator: int | None
    rate: float | None
    available: bool
    measurement: TenantJourneyMeasurement
    definition: str
    limitation: str | None = None


class TenantJourneyMetrics(BaseModel):
    profile_completion: TenantJourneyConversion
    ready_to_move_activation: TenantJourneyConversion
    vacancy_detail_to_enquiry: TenantJourneyConversion
    saved_vacancy_to_enquiry: TenantJourneyConversion
    enquiry_to_viewing: TenantJourneyConversion
    viewing_to_successful_outcome: TenantJourneyConversion
    tenant_time_to_find_accommodation_days: float | None
    tenant_time_to_find_available: bool
    tenant_time_to_find_limitation: str


class TenantJourneyEventCoverage(BaseModel):
    event: str
    available: bool
    source: str
    limitation: str


class TenantJourneyDataQuality(BaseModel):
    enquiries_without_lead_stage_history: int
    viewing_events_without_vacancy_link: int
    saved_listing_history_is_complete: bool
    profile_completion_event_available: bool
    ready_to_move_activation_history_is_complete: bool


class TenantJourneyAnalyticsResponse(BaseModel):
    reporting_period: TenantJourneyPeriod
    counts: TenantJourneyCounts
    metrics: TenantJourneyMetrics
    event_coverage: list[TenantJourneyEventCoverage]
    data_quality: TenantJourneyDataQuality
