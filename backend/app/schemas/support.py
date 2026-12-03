from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


SupportCategory = Literal[
    "account_assistance",
    "listing_assistance",
    "verification_problem",
    "payment_subscription_dispute",
    "technical_support",
    "other",
]
SupportCaseStatus = Literal[
    "open",
    "in_progress",
    "waiting_on_user",
    "resolved",
    "closed",
]
SupportCasePriority = Literal["low", "normal", "high", "urgent"]


class SupportCaseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: SupportCategory
    subject: str = Field(min_length=4, max_length=160)
    details: str = Field(min_length=10, max_length=5000)


class SupportCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: int
    requester_user_id: int
    category: SupportCategory
    subject: str
    details: str
    status: SupportCaseStatus
    priority: SupportCasePriority
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_note: str | None


class AdminSupportCaseResponse(SupportCaseResponse):
    assigned_admin_user_id: int | None
    assigned_at: datetime | None


class SupportCaseHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    case_id: int
    actor_user_id: int
    action: Literal[
        "created",
        "assigned",
        "status_changed",
        "priority_changed",
        "note_added",
    ]
    note: str | None
    created_at: datetime


class SupportCaseAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_admin_user_id: int | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=1000)


class SupportCaseUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SupportCaseStatus | None = None
    priority: SupportCasePriority | None = None
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def require_update_and_resolution_note(self) -> "SupportCaseUpdateRequest":
        if self.status is None and self.priority is None:
            raise ValueError("Provide a status or priority update.")
        if self.status in {"resolved", "closed"} and not (
            self.note and self.note.strip()
        ):
            raise ValueError("A resolution note is required.")
        return self


class SupportCaseNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=2000)
