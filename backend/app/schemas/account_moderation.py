from datetime import datetime
from typing import Annotated, Literal

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


ModerationReason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
]


class AccountModerationRequest(BaseModel):
    reason: ModerationReason


class AccountModerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int = Field(gt=0)
    is_suspended: bool
    action: Literal["restricted", "restored"]
    reason: str
    actor_user_id: int = Field(gt=0)
    created_at: datetime


class AccountModerationHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    target_user_id: int
    actor_user_id: int
    action: str
    reason: str
    created_at: datetime
