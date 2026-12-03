from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


AbuseSignalType = Literal[
    "repeated_reports",
    "listing_activity",
    "failed_authentication",
    "frequent_enquiries",
    "duplicate_enquiries",
    "contact_sharing_attempts",
    "unusual_admin_activity",
]
AbuseIndicatorStatus = Literal[
    "open",
    "investigating",
    "false_positive",
    "confirmed",
    "resolved",
]
AbuseIndicatorPriority = Literal["normal", "high", "urgent"]


class AbuseIndicatorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    indicator_id: int
    signal_type: AbuseSignalType
    subject_type: str
    subject_id: str
    related_resource_type: str | None
    related_resource_id: str | None
    observation_count: int
    threshold: int
    window_minutes: int
    window_start: datetime
    priority: AbuseIndicatorPriority
    status: AbuseIndicatorStatus
    assigned_admin_user_id: int | None
    resolution_note: str | None
    resolved_by_user_id: int | None
    resolved_at: datetime | None
    first_detected_at: datetime
    last_detected_at: datetime
    created_at: datetime
    updated_at: datetime


class AbuseIndicatorAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_admin_user_id: int | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=1000)


class AbuseIndicatorUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "investigating",
        "false_positive",
        "confirmed",
        "resolved",
    ]
    note: str = Field(min_length=1, max_length=2000)


class AbuseIndicatorNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=2000)


class AbuseIndicatorHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    indicator_id: int
    actor_user_id: int
    action: Literal["assigned", "status_changed", "note_added"]
    note: str | None
    created_at: datetime
