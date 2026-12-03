from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.marketplace_analytics import AnalyticsGrain


class MatchingNotificationPeriod(BaseModel):
    start_date: date
    end_date: date
    start_at: datetime
    end_at_exclusive: datetime
    grain: AnalyticsGrain
    as_of: datetime


class AnalyticsConversion(BaseModel):
    numerator: int | None
    denominator: int | None
    rate: float | None
    available: bool
    definition: str
    limitation: str | None = None


class MatchingScoreRange(BaseModel):
    label: str
    minimum_inclusive: int
    maximum_exclusive: int | None
    matches: int


class MatchingAnalytics(BaseModel):
    total_matches_generated: int
    matches_by_score_range: list[MatchingScoreRange]
    average_compatibility_score: float | None
    eligible_tenant_candidates: int
    eligible_vacancy_candidates: int
    matching_executions: int
    average_execution_time_ms: float | None
    currently_stale_matches: int
    match_to_enquiry: AnalyticsConversion
    match_to_viewing: AnalyticsConversion
    match_to_successful_rental: AnalyticsConversion
    historical_run_metrics_available: bool
    historical_run_metrics_limitation: str


class NotificationChannelAnalytics(BaseModel):
    channel: Literal["in_app", "whatsapp"]
    attempts: int
    notifications_attempted: int
    succeeded: int
    failed: int
    pending: int
    retrying_notifications: int
    retry_rate: float | None
    accepted_rate: float | None
    failed_rate: float | None
    provider_confirmed_deliveries: int | None
    provider_confirmed_delivery_rate: float | None
    provider_read_receipts: int | None
    average_processing_latency_seconds: float | None
    average_provider_delivery_latency_seconds: float | None


class NotificationAnalytics(BaseModel):
    notifications_generated: int
    notifications_processed: int
    retry_rate: float | None
    provider_confirmed_whatsapp_deliveries: int
    provider_confirmed_whatsapp_delivery_rate: float | None
    notification_to_vacancy_view: AnalyticsConversion
    notification_to_enquiry: AnalyticsConversion
    duplicate_prevention_enforced: bool
    duplicate_prevention_mechanism: str
    duplicate_suppressions_observed: int | None
    duplicate_suppression_count_available: bool
    channels: list[NotificationChannelAnalytics]


class AnalyticsEventCoverage(BaseModel):
    event: str
    available: bool
    source: str
    limitation: str


class MatchingNotificationAnalyticsResponse(BaseModel):
    reporting_period: MatchingNotificationPeriod
    matching: MatchingAnalytics
    notifications: NotificationAnalytics
    event_coverage: list[AnalyticsEventCoverage]
