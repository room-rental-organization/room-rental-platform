from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


VerificationType = Literal[
    "tenant_identity",
    "landlord_identity",
    "property_authorization",
]
VerificationStatus = Literal[
    "not_started",
    "pending",
    "needs_information",
    "approved",
    "rejected",
    "expired",
]
class AccountPhoneVerificationStartRequest(BaseModel):
    consent: Literal[True]


class AccountPhoneVerificationStatusResponse(BaseModel):
    verified: bool
    status: VerificationStatus
    submitted_at: datetime | None = None
    reviewed_at: datetime | None = None
    expires_at: datetime | None = None
    verification_disclaimer: str = (
        "Verification confirms a check at a point in time and is not a "
        "guarantee that a person or property is risk-free."
    )


EvidenceStatement = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=10, max_length=1000),
]
DecisionReason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
]


class VerificationSubmissionRequest(BaseModel):
    verification_type: VerificationType
    listing_id: int | None = Field(default=None, gt=0)
    evidence_statement: EvidenceStatement

    @model_validator(mode="after")
    def validate_subject(self) -> "VerificationSubmissionRequest":
        if (
            self.verification_type
            in {"tenant_identity", "landlord_identity"}
            and self.listing_id is not None
        ):
            raise ValueError("Identity verification cannot reference a listing.")
        if (
            self.verification_type == "property_authorization"
            and self.listing_id is None
        ):
            raise ValueError("Property authorization requires a listing.")
        return self


class VerificationResubmissionRequest(BaseModel):
    evidence_statement: EvidenceStatement


class VerificationDecisionRequest(BaseModel):
    action: Literal["approve", "reject", "request_information"]
    reason: DecisionReason | None = None

    @model_validator(mode="after")
    def require_decision_note(self) -> "VerificationDecisionRequest":
        if self.reason is None:
            raise ValueError("A decision note is required.")
        return self


class VerificationRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: int
    verification_type: VerificationType
    listing_id: int | None
    status: VerificationStatus
    decision_reason: str | None
    expires_at: datetime | None
    reviewed_at: datetime | None = None
    submitted_at: datetime
    updated_at: datetime


class AdminVerificationRequestResponse(VerificationRequestResponse):
    user_id: int
    evidence_statement: str
    reviewer_user_id: int | None = None


class AdminVerificationEvidenceResponse(BaseModel):
    evidence_id: int
    content_type: Literal["application/pdf", "image/jpeg", "image/png"]
    file_size_bytes: int
    uploaded_at: datetime


class VerificationHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    history_id: int
    request_id: int
    actor_user_id: int | None
    actor_type: Literal["user", "system"]
    action: Literal[
        "submitted",
        "resubmitted",
        "approved",
        "rejected",
        "information_requested",
        "expired",
        "evidence_accessed",
        "evidence_purged",
    ]
    note: str | None
    created_at: datetime


PublicTrustStatus = Literal[
    "verified",
    "under_review",
    "rejected",
    "expired",
    "unverified",
]


class PublicListingTrustIndicators(BaseModel):
    phone_verified: bool
    phone_status: PublicTrustStatus
    phone_confirmed_at: datetime | None
    identity_status: PublicTrustStatus
    property_authorization_status: PublicTrustStatus
    identity_confirmed_at: datetime | None
    property_authorization_confirmed_at: datetime | None
    listing_moderation_status: Literal[
        "approved",
        "rejected",
        "flagged",
    ] | None
    listing_moderated_at: datetime | None
    listing_updated_at: datetime
    verification_disclaimer: str = (
        "Verification reflects checks recorded at review time and does not "
        "guarantee that a person or property is risk-free."
    )


class PublicTenantTrustIndicators(BaseModel):
    phone_status: PublicTrustStatus
    phone_confirmed_at: datetime | None
    identity_status: PublicTrustStatus
    identity_confirmed_at: datetime | None
    verification_disclaimer: str = (
        "Verification reflects checks recorded at review time and does not "
        "guarantee that a person is risk-free."
    )


class PublicLandlordTrustResponse(PublicListingTrustIndicators):
    active_listing_count: int = Field(ge=0)
    account_created_at: datetime
