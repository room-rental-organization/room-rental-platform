from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


LandlordAnalyticsGrain = Literal["daily", "weekly", "monthly"]


class LandlordAnalyticsPeriod(BaseModel):
    start_date: date
    end_date: date
    start_at: datetime
    end_at_exclusive: datetime
    grain: LandlordAnalyticsGrain


class LandlordAnalyticsScope(BaseModel):
    scope: Literal["landlord", "listing", "property"]
    listing_id: int | None = None
    listing_title: str | None = None
    property_address: str | None = None
    scope_note: str


class LandlordPerformanceMetrics(BaseModel):
    current_open_vacancies: int
    upcoming_vacancies: int
    filled_vacancies: int
    enquiries: int
    relevant_vacancies: int
    average_enquiries_per_vacancy: float | None
    completed_viewings: int
    viewing_conversion_rate: float | None
    average_time_to_fill_days: float | None
    average_enquiry_response_hours: float | None
    active_interested_tenants: int
    unresolved_enquiries: int
    delayed_enquiry_responses: int


class LandlordVacancyPerformance(BaseModel):
    vacancy_id: int
    listing_id: int
    listing_title: str
    availability_date: date
    current_status: str
    enquiries: int
    completed_viewings: int
    viewing_conversion_rate: float | None
    average_response_hours: float | None
    time_to_fill_days: float | None
    insights: list[str]


class LandlordPerformanceBucket(BaseModel):
    bucket_start: date
    vacancies_opened: int = 0
    vacancies_filled: int = 0
    enquiries: int = 0
    completed_viewings: int = 0


class LandlordAnalyticsDataQuality(BaseModel):
    enquiries_without_vacancy_link: int
    enquiries_without_response_history: int
    fills_without_valid_open_history: int
    filled_vacancies_without_occupancy: int
    preference_limitation_available: bool
    preference_limitation_note: str


class LandlordPerformanceAnalyticsResponse(BaseModel):
    as_of: datetime
    reporting_period: LandlordAnalyticsPeriod
    scope: LandlordAnalyticsScope
    metrics: LandlordPerformanceMetrics
    vacancies: list[LandlordVacancyPerformance]
    buckets: list[LandlordPerformanceBucket]
    data_quality: LandlordAnalyticsDataQuality
    metric_definitions: dict[str, str]
    insight_rules: dict[str, str]
