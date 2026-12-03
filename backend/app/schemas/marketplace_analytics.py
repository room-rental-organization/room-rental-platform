from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


AnalyticsGrain = Literal["daily", "weekly", "monthly"]


class MarketplaceAnalyticsPeriod(BaseModel):
    start_date: date
    end_date: date
    start_at: datetime
    end_at_exclusive: datetime
    grain: AnalyticsGrain


class MarketplaceAnalyticsInventory(BaseModel):
    as_of: datetime
    registered_tenants: int
    registered_landlords: int
    total_rooms: int
    total_properties: int | None
    property_count_available: bool
    property_count_note: str
    active_vacancies: int
    upcoming_vacancies: int
    filled_vacancies: int
    cancelled_vacancies: int
    expired_vacancies: int
    total_enquiries: int
    active_enquiries: int


class MarketplaceAnalyticsMetrics(BaseModel):
    vacancies_opened: int
    vacancies_filled: int
    vacancy_fill_rate_numerator: int
    vacancy_fill_rate_denominator: int
    enquiries: int
    completed_viewings: int
    average_time_to_fill_days: float | None
    average_landlord_response_hours: float | None
    vacancy_fill_rate: float | None
    vacancy_enquiry_conversion_rate: float | None
    tenant_to_vacancy_match_conversion_rate: float | None


class MarketplaceAnalyticsDataQuality(BaseModel):
    fills_without_prior_open_event: int
    filled_events_without_occupancy: int
    enquiries_without_lead_history: int
    enquiries_without_landlord_response_record: int


class MarketplaceAnalyticsBucket(BaseModel):
    bucket_start: date
    tenant_registrations: int = 0
    landlord_registrations: int = 0
    vacancies_opened: int = 0
    vacancies_filled: int = 0
    enquiries: int = 0
    completed_viewings: int = 0
    match_exposures: int = 0
    match_conversions: int = 0


class MarketplaceAnalyticsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reporting_period: MarketplaceAnalyticsPeriod
    inventory: MarketplaceAnalyticsInventory
    metrics: MarketplaceAnalyticsMetrics
    data_quality: MarketplaceAnalyticsDataQuality
    buckets: list[MarketplaceAnalyticsBucket]
    metric_definitions: dict[str, str]
