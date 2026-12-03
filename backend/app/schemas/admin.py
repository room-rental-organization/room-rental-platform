from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LandlordRoleGrantResponse(BaseModel):
    user_id: int = Field(gt=0)
    role: Literal["landlord"] = "landlord"
    granted: bool


class LandlordRoleGrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("A reason is required.")
        return normalized


class AdminRoleAssignmentHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    target_user_id: int
    actor_user_id: int
    role_name: Literal["landlord"]
    action: Literal["granted"]
    reason: str
    created_at: datetime
