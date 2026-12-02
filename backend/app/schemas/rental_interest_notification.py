from __future__ import annotations

from datetime import datetime, time
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


NotificationEventType = Literal[
    "interest_registered",
    "interest_status_updated",
    "interest_promoted",
    "interest_expired",
    "opportunity_closed",
    "interest_withdrawn",
    "saved_search_match",
    "vacancy_match",
    "vacancy_updated",
    "enquiry_updated",
    "viewing_updated",
]

NotificationPreferenceCategory = Literal[
    "vacancy_match",
    "saved_search",
    "enquiry_updates",
    "viewing_updates",
    "rental_interest_updates",
]
NotificationPreferenceChannel = Literal["in_app", "whatsapp"]


class NotificationDigestRecommendationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    listing_id: int | None
    vacancy_id: int | None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notification_id: int
    interest_id: int | None = None
    listing_id: int | None = None
    vacancy_id: int | None = None
    tenant_profile_id: int | None = None
    contact_request_id: int | None = None
    lead_id: int | None = None
    event_type: NotificationEventType
    title: str
    body: str
    created_at: datetime
    read_at: datetime | None
    digest_count: int = 1
    digest_items: list[NotificationDigestRecommendationResponse] = Field(
        default_factory=list,
    )


class RentalInterestNotificationResponse(NotificationResponse):
    interest_id: int
    listing_id: int


class NotificationPreferenceUpdateRequest(BaseModel):
    enabled: bool
    consent_accepted: bool = False


class NotificationPreferenceResponse(BaseModel):
    in_app_enabled: bool
    in_app_consented_at: datetime | None
    whatsapp_enabled: bool
    whatsapp_consented_at: datetime | None
    whatsapp_available: bool


class NotificationPreferenceSettingResponse(BaseModel):
    event_category: NotificationPreferenceCategory
    channel: NotificationPreferenceChannel
    enabled: bool
    consented_at: datetime | None
    updated_at: datetime | None
    supported: bool
    available: bool


class NotificationDeliveryScheduleResponse(BaseModel):
    timezone: str = "UTC"
    saved_search_frequency: Literal["immediate", "daily"] = "immediate"
    quiet_hours_enabled: bool = False
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None


class NotificationPreferencesResponse(BaseModel):
    settings: list[NotificationPreferenceSettingResponse]
    email_supported: bool = False
    frequency_supported: bool = True
    frequency: Literal["immediate", "daily"] = "immediate"
    delivery_schedule: NotificationDeliveryScheduleResponse


class NotificationDeliveryScheduleUpdateRequest(BaseModel):
    timezone: str = "UTC"
    saved_search_frequency: Literal["immediate", "daily"] = "immediate"
    quiet_hours_enabled: bool = False
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("A valid IANA timezone is required.") from exc
        return value

    @model_validator(mode="after")
    def validate_quiet_hours(self) -> NotificationDeliveryScheduleUpdateRequest:
        if self.quiet_hours_enabled and (
            self.quiet_hours_start is None
            or self.quiet_hours_end is None
            or self.quiet_hours_start == self.quiet_hours_end
        ):
            raise ValueError(
                "Enabled quiet hours require different start and end times.",
            )
        return self


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int


class NotificationHistoryPageResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    limit: int
    offset: int
    has_more: bool


class NotificationMarkAllReadResponse(BaseModel):
    updated_count: int
    read_at: datetime
