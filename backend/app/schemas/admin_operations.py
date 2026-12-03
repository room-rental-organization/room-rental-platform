from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AdminPermissionValue = Literal[
    "operations.read",
    "accounts.read",
    "accounts.restrict",
    "accounts.roles",
    "listings.review",
    "vacancies.read",
    "vacancies.manage",
    "reports.read",
    "reports.manage",
    "reports.resolve",
    "disputes.read",
    "disputes.resolve",
    "verification.review",
    "verification.evidence.read",
    "notifications.read",
    "permissions.manage",
    "audit.read",
    "abuse.read",
    "abuse.manage",
    "support.read",
    "support.manage",
]


class AdminModuleAvailability(BaseModel):
    available: bool
    message: str | None = None


class AdminActivityResponse(BaseModel):
    event_type: Literal[
        "account_moderation",
        "listing_moderation",
        "report",
        "lead_dispute",
        "verification",
        "vacancy",
        "admin_permission",
        "role_assignment",
        "support_case",
        "abuse_indicator",
    ]
    target_id: int
    action: str
    actor_user_id: int | None
    created_at: datetime


class AdminOperationsOverviewResponse(BaseModel):
    as_of: datetime
    registered_tenants: int = Field(ge=0)
    registered_landlords: int = Field(ge=0)
    active_accounts: int = Field(ge=0)
    restricted_accounts: int = Field(ge=0)
    open_vacancies: int = Field(ge=0)
    open_vacancies_past_expiration: int = Field(default=0, ge=0)
    upcoming_vacancies_past_availability_date: int = Field(default=0, ge=0)
    moderated_listings: int = Field(ge=0)
    pending_verifications: int = Field(ge=0)
    outstanding_reports: int = Field(ge=0)
    open_disputes: int = Field(ge=0)
    open_support_cases: int = Field(ge=0)
    open_abuse_indicators: int = Field(ge=0)
    subscriptions: AdminModuleAvailability
    payments: AdminModuleAvailability
    support: AdminModuleAvailability
    recent_activity: list[AdminActivityResponse]


class AdminUserResponse(BaseModel):
    user_id: int
    full_name: str
    roles: list[str]
    is_suspended: bool
    created_at: datetime


class AdminVacancyResponse(BaseModel):
    vacancy_id: int
    listing_id: int
    listing_title: str
    listing_address: str
    landlord_user_id: int
    landlord_name: str
    availability_date: date
    monthly_rent: Decimal
    status: Literal[
        "upcoming",
        "open",
        "paused",
        "filled",
        "cancelled",
        "expired",
    ]
    expires_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdminPermissionGrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    permission: AdminPermissionValue
    reason: str = Field(min_length=1, max_length=1000)


class AdminPermissionResponse(BaseModel):
    user_id: int
    permissions: list[AdminPermissionValue]


class AdminPermissionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    target_user_id: int
    actor_user_id: int | None
    actor_type: Literal["user", "system"]
    permission: AdminPermissionValue
    action: Literal["granted", "revoked"]
    reason: str
    created_at: datetime


class AdminAuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: int
    actor_user_id: int | None
    actor_role: str
    action_type: str
    resource_type: str
    resource_id: str | None
    created_at: datetime
    outcome: Literal["success", "denied", "failed"]
    reason: str | None
    request_id: str | None


class AccountModerationHistoryResponse(BaseModel):
    history_id: int
    target_user_id: int
    actor_user_id: int
    action: Literal["restricted", "restored"]
    reason: str
    created_at: datetime
