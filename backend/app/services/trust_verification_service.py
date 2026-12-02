from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.verification_evidence import decrypt_evidence, encrypt_evidence
from app.core.whatsapp_privacy import normalize_phone_number, phone_lookup_hash
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.trust_verification import (
    TrustVerificationEvidence,
    TrustVerificationHistory,
    TrustVerificationRequest,
)
from app.models.user import User
from app.models.whatsapp import WhatsAppContact
from app.repositories.listing_repository import ListingRepository
from app.repositories.role_repository import RoleRepository
from app.repositories.trust_verification_repository import (
    TrustVerificationRepository,
)
from app.schemas.trust_verification import (
    AccountPhoneVerificationStatusResponse,
    AdminVerificationEvidenceResponse,
    AdminVerificationRequestResponse,
    PublicLandlordTrustResponse,
    PublicListingTrustIndicators,
    PublicTenantTrustIndicators,
    PublicTrustStatus,
    VerificationDecisionRequest,
    VerificationRequestResponse,
    VerificationResubmissionRequest,
    VerificationSubmissionRequest,
)
from app.services.listing_service import ListingService
from app.services.security_audit_service import (
    actor_role_for_user,
    record_security_audit,
)


class TrustVerificationError(Exception):
    pass


class VerificationRequestNotFoundError(TrustVerificationError):
    pass


class VerificationSubmissionStateError(TrustVerificationError):
    pass


class VerificationRateLimitError(TrustVerificationError):
    pass


class VerificationListingError(TrustVerificationError):
    pass


class VerificationEvidenceError(TrustVerificationError):
    pass


class VerificationRoleError(TrustVerificationError):
    pass


class VerificationRequiredError(TrustVerificationError):
    pass


@dataclass(frozen=True)
class _PhoneVerificationState:
    phone_no: str
    verified_at: datetime | None
    expires_at: datetime | None
    lookup_hash: str | None
    submitted_at: datetime | None
    code_expires_at: datetime | None


@dataclass(frozen=True)
class _VerificationTrustState:
    status: str
    reviewed_at: datetime | None
    expires_at: datetime | None


class TrustVerificationService:
    PENDING = "pending"
    NEEDS_INFORMATION = "needs_information"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    NOT_STARTED = "not_started"
    MAX_EVIDENCE_PER_REQUEST = 5
    ACTIVE_REQUEST_CONSTRAINTS = {
        "uq_trust_verification_active_profile",
        "uq_trust_verification_active_listing",
    }

    def __init__(self, db: Session) -> None:
        self._db = db
        self._requests = TrustVerificationRepository(db)
        self._listings = ListingRepository(db)
        self._roles = RoleRepository(db)
        self._public_listings = ListingService(self._listings)
        self._max_submissions_per_day = (
            get_settings().trust_verification_max_submissions_per_day
        )

    def list_for_user(self, user_id: int) -> list[VerificationRequestResponse]:
        self.expire_due_verifications()
        return [
            self._user_response(request)
            for request in self._requests.list_for_user(user_id)
        ]

    def submit(
        self,
        user_id: int,
        submission: VerificationSubmissionRequest,
    ) -> VerificationRequestResponse:
        self._require_role_for_type(user_id, submission.verification_type)
        if submission.verification_type == "property_authorization":
            listing = self._listings.get_owned(
                submission.listing_id or 0,
                user_id,
            )
            if listing is None:
                raise VerificationListingError(
                    "The listing does not belong to this landlord.",
                )
            if listing.status in {"removed", "closed"}:
                raise VerificationListingError(
                    "This listing is not eligible for authorization review.",
                )

        latest = self._requests.latest_for_subject(
            user_id,
            submission.verification_type,
            submission.listing_id,
        )
        if latest is not None and latest.status in {
            self.PENDING,
            self.NEEDS_INFORMATION,
        }:
            raise VerificationSubmissionStateError(
                "A verification request is already awaiting action.",
            )

        now = self._now()
        self._enforce_submission_limit(user_id, now)
        request = TrustVerificationRequest(
            user_id=user_id,
            verification_type=submission.verification_type,
            listing_id=submission.listing_id,
            status=self.PENDING,
            evidence_statement=submission.evidence_statement,
            expires_at=now
            + timedelta(
                days=get_settings().verification_pending_expiry_days,
            ),
        )
        try:
            self._requests.add(request)
            self._requests.add_history(
                request.request_id,
                user_id,
                "submitted",
            )
            record_security_audit(
                self._db,
                actor_user_id=user_id,
                actor_role=actor_role_for_user(self._db, user_id),
                action_type="verification.submitted",
                resource_type="verification",
                resource_id=request.request_id,
            )
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            self._raise_duplicate_submission(exc)
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return VerificationRequestResponse.model_validate(request)

    def resubmit(
        self,
        request_id: int,
        user_id: int,
        submission: VerificationResubmissionRequest,
    ) -> VerificationRequestResponse:
        request = self._requests.get_for_user(
            request_id,
            user_id,
            for_update=True,
        )
        if request is None:
            raise VerificationRequestNotFoundError(
                "Verification request does not exist.",
            )
        allowed_statuses = {
            self.REJECTED,
            self.NEEDS_INFORMATION,
            self.EXPIRED,
        }
        now = self._now()
        if (
            request.status
            in {self.APPROVED, self.PENDING, self.NEEDS_INFORMATION}
            and request.expires_at is not None
            and self._as_utc(request.expires_at) <= now
        ):
            if request.status in {self.PENDING, self.NEEDS_INFORMATION}:
                self._requests.set_evidence_retention_if_unset(
                    request.request_id,
                    now
                    + timedelta(
                        days=get_settings().verification_evidence_retention_days,
                    ),
                )
            request.status = self.EXPIRED
            request.updated_at = now
            self._requests.add_history(
                request.request_id,
                None,
                "expired",
                actor_type="system",
            )
        if request.status not in allowed_statuses:
            raise VerificationSubmissionStateError(
                "Only rejected, expired, or information-requested submissions can be resubmitted.",
            )
        self._require_role_for_type(user_id, request.verification_type)

        self._enforce_submission_limit(user_id, now)
        self._requests.purge_evidence_for_request(
            request.request_id,
            now=now,
        )
        request.evidence_statement = submission.evidence_statement
        request.status = self.PENDING
        request.decision_reason = None
        request.reviewer_user_id = None
        request.reviewed_at = None
        request.submitted_at = now
        request.updated_at = now
        request.expires_at = now + timedelta(
            days=get_settings().verification_pending_expiry_days,
        )
        self._requests.add_history(
            request.request_id,
            user_id,
            "resubmitted",
        )
        record_security_audit(
            self._db,
            actor_user_id=user_id,
            actor_role=actor_role_for_user(self._db, user_id),
            action_type="verification.resubmitted",
            resource_type="verification",
            resource_id=request.request_id,
        )
        self._commit()
        return self._user_response(request)

    def list_for_admin(
        self,
        status_filter: str | None = None,
    ) -> list[AdminVerificationRequestResponse]:
        self.expire_due_verifications()
        return [
            AdminVerificationRequestResponse.model_validate(request)
            for request in self._requests.list_for_admin(status_filter)
        ]

    def get_history(
        self,
        request_id: int,
    ) -> list[TrustVerificationHistory]:
        if self._requests.get_for_admin(request_id) is None:
            raise VerificationRequestNotFoundError(
                "Verification request does not exist.",
            )
        return self._requests.list_history(request_id)

    def decide(
        self,
        request_id: int,
        admin_id: int,
        decision: VerificationDecisionRequest,
    ) -> AdminVerificationRequestResponse:
        request = self._requests.get_for_admin(request_id, for_update=True)
        if request is None:
            raise VerificationRequestNotFoundError(
                "Verification request does not exist.",
            )
        decision_time = self._now()
        if (
            request.status == self.PENDING
            and request.expires_at is not None
            and self._as_utc(request.expires_at) <= decision_time
        ):
            request.status = self.EXPIRED
            request.updated_at = decision_time
            self._requests.set_evidence_retention_if_unset(
                request.request_id,
                decision_time
                + timedelta(
                    days=get_settings().verification_evidence_retention_days,
                ),
            )
            self._requests.add_history(
                request.request_id,
                None,
                "expired",
                actor_type="system",
            )
            record_security_audit(
                self._db,
                actor_user_id=None,
                actor_role="system",
                action_type="verification.expired",
                resource_type="verification",
                resource_id=request.request_id,
            )
            self._commit()
            raise VerificationSubmissionStateError(
                "This verification request has expired.",
            )
        if request.status != self.PENDING:
            raise VerificationSubmissionStateError(
                "Only pending verification requests can be reviewed.",
            )
        if not self._requests.list_evidence(request_id):
            raise VerificationEvidenceError(
                "At least one verification document is required before review.",
            )

        action_map = {
            "approve": (self.APPROVED, "approved"),
            "reject": (self.REJECTED, "rejected"),
            "request_information": (
                self.NEEDS_INFORMATION,
                "information_requested",
            ),
        }
        request.status, action = action_map[decision.action]
        request.decision_reason = (
            decision.reason.strip()
            if decision.reason is not None
            else None
        )
        request.reviewed_at = decision_time
        request.reviewer_user_id = admin_id
        if decision.action == "approve":
            request.expires_at = (
                decision_time
                + timedelta(
                    days=get_settings().verification_validity_days,
                )
            )
        elif decision.action == "request_information":
            request.expires_at = decision_time + timedelta(
                days=get_settings().verification_pending_expiry_days,
            )
        else:
            request.expires_at = None
        self._requests.set_evidence_retention(
            request.request_id,
            decision_time
            + timedelta(
                days=get_settings().verification_evidence_retention_days,
            ),
        )
        request.updated_at = decision_time
        self._requests.add_history(
            request.request_id,
            admin_id,
            action,
            request.decision_reason,
        )
        record_security_audit(
            self._db,
            actor_user_id=admin_id,
            actor_role="admin",
            action_type=f"verification.{action}",
            resource_type="verification",
            resource_id=request.request_id,
            reason="Verification decision is retained in verification history.",
            monitor_abuse=True,
        )
        self._commit()
        return AdminVerificationRequestResponse.model_validate(request)

    def phone_status(
        self,
        user_id: int,
    ) -> AccountPhoneVerificationStatusResponse:
        user = self._db.get(User, user_id)
        contact = self._db.get(WhatsAppContact, user_id)
        state = (
            _PhoneVerificationState(
                phone_no=user.phone_no,
                verified_at=user.phone_verified_at,
                expires_at=user.phone_verified_expires_at,
                lookup_hash=contact.phone_lookup_hash if contact else None,
                submitted_at=contact.verification_sent_at if contact else None,
                code_expires_at=(
                    contact.verification_expires_at if contact else None
                ),
            )
            if user is not None
            else None
        )
        return self._phone_status_for(state, self._now())

    @classmethod
    def _phone_status_for(
        cls,
        state: _PhoneVerificationState | None,
        now: datetime,
    ) -> AccountPhoneVerificationStatusResponse:
        if state is None:
            return AccountPhoneVerificationStatusResponse(
                verified=False,
                status=cls.NOT_STARTED,
            )
        if state.verified_at is not None:
            expires_at = state.expires_at
            if expires_at is not None and cls._as_utc(expires_at) > now:
                status_value = cls.APPROVED
            else:
                status_value = cls.EXPIRED
            return AccountPhoneVerificationStatusResponse(
                verified=status_value == cls.APPROVED,
                status=status_value,
                submitted_at=state.submitted_at,
                reviewed_at=state.verified_at,
                expires_at=expires_at,
            )

        submitted_at = None
        status_value = cls.NOT_STARTED
        if (
            state.submitted_at is not None
            and state.lookup_hash is not None
            and cls._matches_registered_phone(
                state.phone_no,
                state.lookup_hash,
            )
        ):
            submitted_at = state.submitted_at
            if (
                state.code_expires_at is not None
                and cls._as_utc(state.code_expires_at) > now
            ):
                status_value = cls.PENDING
            elif state.code_expires_at is not None:
                status_value = cls.EXPIRED
        return AccountPhoneVerificationStatusResponse(
            verified=False,
            status=status_value,
            submitted_at=submitted_at,
            expires_at=state.expires_at,
        )

    def public_tenant_trust_for_users(
        self,
        tenant_ids: Sequence[int],
    ) -> dict[int, PublicTenantTrustIndicators]:
        if not tenant_ids:
            return {}
        identity_match = and_(
            TrustVerificationRequest.user_id == User.user_id,
            TrustVerificationRequest.verification_type == "tenant_identity",
            TrustVerificationRequest.listing_id.is_(None),
        )
        rows = self._db.execute(
            select(
                User.user_id,
                User.phone_no,
                User.phone_verified_at,
                User.phone_verified_expires_at,
                WhatsAppContact.phone_lookup_hash,
                WhatsAppContact.verification_sent_at,
                WhatsAppContact.verification_expires_at,
                TrustVerificationRequest.status,
                TrustVerificationRequest.reviewed_at,
                TrustVerificationRequest.expires_at,
            )
            .outerjoin(
                WhatsAppContact,
                WhatsAppContact.user_id == User.user_id,
            )
            .outerjoin(TrustVerificationRequest, identity_match)
            .where(User.user_id.in_(tenant_ids))
            .order_by(
                User.user_id,
                TrustVerificationRequest.submitted_at.desc(),
                TrustVerificationRequest.request_id.desc(),
            ),
        ).all()
        accounts: dict[int, _PhoneVerificationState] = {}
        identities: dict[int, _VerificationTrustState] = {}
        for (
            user_id,
            phone_no,
            phone_verified_at,
            phone_verified_expires_at,
            phone_lookup_hash_value,
            verification_sent_at,
            verification_expires_at,
            identity_status_value,
            identity_reviewed_at,
            identity_expires_at,
        ) in rows:
            accounts[user_id] = _PhoneVerificationState(
                phone_no=phone_no,
                verified_at=phone_verified_at,
                expires_at=phone_verified_expires_at,
                lookup_hash=phone_lookup_hash_value,
                submitted_at=verification_sent_at,
                code_expires_at=verification_expires_at,
            )
            if identity_status_value is not None:
                identities.setdefault(
                    user_id,
                    _VerificationTrustState(
                        status=identity_status_value,
                        reviewed_at=identity_reviewed_at,
                        expires_at=identity_expires_at,
                    ),
                )
        current_time = self._now()
        summaries: dict[int, PublicTenantTrustIndicators] = {}
        for tenant_id in tenant_ids:
            phone_state = accounts.get(tenant_id)
            if phone_state is None:
                raise RuntimeError(
                    "Eligible tenant profile has no account record.",
                )
            phone = self._phone_status_for(phone_state, current_time)
            identity = identities.get(tenant_id)
            identity_status = self._public_status(identity)
            summaries[tenant_id] = PublicTenantTrustIndicators(
                phone_status=self._public_phone_status(phone.status),
                phone_confirmed_at=(
                    phone.reviewed_at
                    if phone.status in {self.APPROVED, self.EXPIRED}
                    else None
                ),
                identity_status=identity_status,
                identity_confirmed_at=(
                    identity.reviewed_at
                    if self._was_confirmed(identity)
                    else None
                ),
            )
        return summaries

    def public_trust_for_matching_listings(
        self,
        listings: Sequence[Listing],
    ) -> dict[int, PublicListingTrustIndicators]:
        if not listings:
            return {}
        listing_ids = [listing.listing_id for listing in listings]
        verification_match = or_(
            and_(
                TrustVerificationRequest.user_id == User.user_id,
                TrustVerificationRequest.verification_type
                == "landlord_identity",
                TrustVerificationRequest.listing_id.is_(None),
            ),
            and_(
                TrustVerificationRequest.user_id == User.user_id,
                TrustVerificationRequest.listing_id == Listing.listing_id,
                TrustVerificationRequest.verification_type
                == "property_authorization",
            ),
        )
        rows = self._db.execute(
            select(
                Listing.listing_id,
                User.user_id,
                User.phone_no,
                User.phone_verified_at,
                User.phone_verified_expires_at,
                WhatsAppContact.phone_lookup_hash,
                WhatsAppContact.verification_sent_at,
                WhatsAppContact.verification_expires_at,
                TrustVerificationRequest.verification_type,
                TrustVerificationRequest.status,
                TrustVerificationRequest.reviewed_at,
                TrustVerificationRequest.expires_at,
            )
            .join(User, User.user_id == Listing.landlord_id)
            .outerjoin(
                WhatsAppContact,
                WhatsAppContact.user_id == User.user_id,
            )
            .outerjoin(TrustVerificationRequest, verification_match)
            .where(Listing.listing_id.in_(listing_ids))
            .order_by(
                Listing.listing_id,
                TrustVerificationRequest.verification_type,
                TrustVerificationRequest.submitted_at.desc(),
                TrustVerificationRequest.request_id.desc(),
            ),
        ).all()
        accounts: dict[int, _PhoneVerificationState] = {}
        identities: dict[int, _VerificationTrustState] = {}
        property_authorizations: dict[int, _VerificationTrustState] = {}
        for (
            listing_id,
            user_id,
            phone_no,
            phone_verified_at,
            phone_verified_expires_at,
            phone_lookup_hash_value,
            verification_sent_at,
            verification_expires_at,
            verification_type,
            request_status,
            request_reviewed_at,
            request_expires_at,
        ) in rows:
            accounts[listing_id] = _PhoneVerificationState(
                phone_no=phone_no,
                verified_at=phone_verified_at,
                expires_at=phone_verified_expires_at,
                lookup_hash=phone_lookup_hash_value,
                submitted_at=verification_sent_at,
                code_expires_at=verification_expires_at,
            )
            if verification_type is None or request_status is None:
                continue
            state = _VerificationTrustState(
                status=request_status,
                reviewed_at=request_reviewed_at,
                expires_at=request_expires_at,
            )
            if verification_type == "landlord_identity":
                identities.setdefault(user_id, state)
            else:
                property_authorizations.setdefault(listing_id, state)
        current_time = self._now()
        summaries: dict[int, PublicListingTrustIndicators] = {}
        for listing in listings:
            phone_state = accounts.get(listing.listing_id)
            if phone_state is None:
                raise RuntimeError(
                    "Eligible listing has no landlord account record.",
                )
            identity = identities.get(listing.landlord_id)
            property_authorization = property_authorizations.get(
                listing.listing_id,
            )
            identity_status = self._public_status(identity)
            property_status = self._public_status(property_authorization)
            phone = self._phone_status_for(phone_state, current_time)
            summary = PublicListingTrustIndicators(
                **self._public_listing_trust_values(
                    listing,
                    phone_status=self._public_phone_status(phone.status),
                    phone_confirmed_at=(
                        phone.reviewed_at
                        if phone.status in {self.APPROVED, self.EXPIRED}
                        else None
                    ),
                    identity=identity,
                    identity_status=identity_status,
                    property_authorization=property_authorization,
                    property_status=property_status,
                    moderation=None,
                ),
            )
            summaries[listing.listing_id] = summary.model_copy(
                update={
                    "listing_moderation_status": "approved",
                },
            )
        return summaries

    def add_evidence(
        self,
        request_id: int,
        user_id: int,
        content: bytes,
        content_type: str,
    ) -> AdminVerificationEvidenceResponse:
        if not self._valid_evidence(content, content_type):
            raise VerificationEvidenceError(
                "Upload a valid PDF, JPEG, or PNG document no larger than 10 MB.",
            )
        request = self._requests.get_for_user(
            request_id,
            user_id,
            for_update=True,
        )
        if request is None:
            raise VerificationRequestNotFoundError(
                "Verification request does not exist.",
            )
        if request.status != self.PENDING:
            raise VerificationSubmissionStateError(
                "Documents can only be uploaded to a pending request.",
            )
        if (
            len(self._requests.list_evidence(request_id))
            >= self.MAX_EVIDENCE_PER_REQUEST
        ):
            raise VerificationEvidenceError(
                "A request may contain at most five documents.",
            )
        evidence = TrustVerificationEvidence(
            request_id=request_id,
            content_type=content_type,
            file_size_bytes=len(content),
            encrypted_content=encrypt_evidence(request_id, content),
            uploaded_at=self._now(),
        )
        self._db.add(evidence)
        record_security_audit(
            self._db,
            actor_user_id=user_id,
            actor_role=actor_role_for_user(self._db, user_id),
            action_type="verification.evidence_uploaded",
            resource_type="verification",
            resource_id=request_id,
            monitor_abuse=True,
        )
        self._commit()
        return AdminVerificationEvidenceResponse(
            evidence_id=evidence.evidence_id,
            content_type=evidence.content_type,
            file_size_bytes=evidence.file_size_bytes,
            uploaded_at=evidence.uploaded_at,
        )

    def list_evidence_for_admin(
        self,
        request_id: int,
        admin_id: int,
    ) -> list[AdminVerificationEvidenceResponse]:
        self._get_admin_request(request_id)
        evidence_records = self._requests.list_evidence(request_id)
        record_security_audit(
            self._db,
            actor_user_id=admin_id,
            actor_role="admin",
            action_type="verification.evidence_listed",
            resource_type="verification",
            resource_id=request_id,
        )
        self._commit()
        now = self._now()
        return [
            AdminVerificationEvidenceResponse(
                evidence_id=evidence.evidence_id,
                content_type=evidence.content_type,
                file_size_bytes=evidence.file_size_bytes,
                uploaded_at=evidence.uploaded_at,
            )
            for evidence in evidence_records
            if evidence.retention_until is None
            or self._as_utc(evidence.retention_until) > now
        ]

    def download_evidence_for_admin(
        self,
        request_id: int,
        evidence_id: int,
        admin_id: int,
    ) -> tuple[bytes, str]:
        self._get_admin_request(request_id)
        evidence = self._requests.get_evidence(
            request_id,
            evidence_id,
            for_update=True,
        )
        if (
            evidence is None
            or evidence.deleted_at is not None
            or evidence.encrypted_content is None
            or (
                evidence.retention_until is not None
                and self._as_utc(evidence.retention_until) <= self._now()
            )
        ):
            raise VerificationRequestNotFoundError(
                "Verification evidence does not exist.",
            )
        content = decrypt_evidence(request_id, evidence.encrypted_content)
        self._requests.add_history(
            request_id,
            admin_id,
            "evidence_accessed",
            f"Evidence #{evidence_id} downloaded.",
        )
        record_security_audit(
            self._db,
            actor_user_id=admin_id,
            actor_role="admin",
            action_type="verification.evidence_downloaded",
            resource_type="verification",
            resource_id=request_id,
            reason="Verification evidence downloaded.",
            monitor_abuse=True,
        )
        self._commit()
        return content, evidence.content_type

    def expire_due_verifications(self, *, now: datetime | None = None) -> int:
        current_time = now or self._now()
        expired_requests = self._requests.list_due_for_expiry(current_time)
        for request in expired_requests:
            if request.status in {self.PENDING, self.NEEDS_INFORMATION}:
                self._requests.set_evidence_retention_if_unset(
                    request.request_id,
                    current_time
                    + timedelta(
                        days=get_settings().verification_evidence_retention_days,
                    ),
                )
            request.status = self.EXPIRED
            request.updated_at = current_time
            self._requests.add_history(
                request.request_id,
                None,
                "expired",
                actor_type="system",
            )
            record_security_audit(
                self._db,
                actor_user_id=None,
                actor_role="system",
                action_type="verification.expired",
                resource_type="verification",
                resource_id=request.request_id,
            )
        due_evidence = self._requests.list_due_evidence_purge(current_time)
        purged_by_request: dict[int, int] = {}
        for evidence in due_evidence:
            evidence.encrypted_content = None
            evidence.deleted_at = current_time
            purged_by_request[evidence.request_id] = (
                purged_by_request.get(evidence.request_id, 0) + 1
            )
        for request_id, count in purged_by_request.items():
            self._requests.add_history(
                request_id,
                None,
                "evidence_purged",
                f"{count} evidence file(s) purged after retention.",
                actor_type="system",
            )
        if expired_requests or due_evidence:
            self._commit()
        return len(expired_requests)

    def public_trust_for_listing(
        self,
        listing_id: int,
    ) -> PublicLandlordTrustResponse | None:
        public_listing = self._public_listings.get_public_listing(listing_id)
        if public_listing is None:
            return None
        listing = self._requests.get_listing(listing_id)
        if listing is None:
            return None
        landlord = self._db.get(User, listing.landlord_id)
        if landlord is None:
            return None

        identity = self._requests.latest_for_subject(
            landlord.user_id,
            "landlord_identity",
        )
        property_authorization = self._requests.latest_for_subject(
            landlord.user_id,
            "property_authorization",
            listing_id,
        )
        identity_status = self._public_status(identity)
        property_status = self._public_status(property_authorization)
        phone = self.phone_status(landlord.user_id)
        moderation = self._listings.get_latest_moderation_record(listing_id)
        return PublicLandlordTrustResponse(
            **self._public_listing_trust_values(
                listing,
                phone_status=self._public_phone_status(phone.status),
                phone_confirmed_at=(
                    phone.reviewed_at
                    if phone.status in {self.APPROVED, self.EXPIRED}
                    else None
                ),
                identity=identity,
                identity_status=identity_status,
                property_authorization=property_authorization,
                property_status=property_status,
                moderation=moderation,
            ),
            active_listing_count=self._requests.count_active_listings(
                landlord.user_id,
            ),
            account_created_at=landlord.created_at,
        )

    def public_tenant_trust(
        self,
        tenant_id: int,
    ) -> PublicTenantTrustIndicators:
        return self.public_tenant_trust_for_users([tenant_id])[tenant_id]

    @classmethod
    def _public_listing_trust_values(
        cls,
        listing: Listing,
        *,
        phone_status: PublicTrustStatus,
        phone_confirmed_at: datetime | None,
        identity: TrustVerificationRequest | _VerificationTrustState | None,
        identity_status: PublicTrustStatus,
        property_authorization: (
            TrustVerificationRequest | _VerificationTrustState | None
        ),
        property_status: PublicTrustStatus,
        moderation: ListingModeration | None,
    ) -> dict[str, object]:
        return {
            "phone_verified": phone_status == "verified",
            "phone_status": phone_status,
            "phone_confirmed_at": phone_confirmed_at,
            "identity_status": identity_status,
            "property_authorization_status": property_status,
            "identity_confirmed_at": (
                identity.reviewed_at
                if cls._was_confirmed(identity) and identity is not None
                else None
            ),
            "property_authorization_confirmed_at": (
                property_authorization.reviewed_at
                if (
                    cls._was_confirmed(property_authorization)
                    and property_authorization is not None
                )
                else None
            ),
            "listing_moderation_status": (
                (
                    "approved"
                    if moderation.decision == "restored"
                    else moderation.decision
                    if moderation.decision
                    in {"approved", "rejected", "flagged"}
                    else None
                )
                if moderation is not None
                else None
            ),
            "listing_moderated_at": (
                moderation.decided_at if moderation is not None else None
            ),
            "listing_updated_at": listing.updated_at,
        }

    @classmethod
    def _was_confirmed(
        cls,
        request: TrustVerificationRequest | _VerificationTrustState | None,
    ) -> bool:
        return (
            request is not None
            and request.reviewed_at is not None
            and request.status == cls.APPROVED
        )

    @classmethod
    def _public_phone_status(cls, status: str) -> PublicTrustStatus:
        if status == cls.APPROVED:
            return "verified"
        if status == cls.PENDING:
            return "under_review"
        if status == cls.EXPIRED:
            return "expired"
        return "unverified"

    def _enforce_submission_limit(self, user_id: int, now: datetime) -> None:
        if (
            self._requests.count_submissions_since(
                user_id,
                now - timedelta(days=1),
            )
            >= self._max_submissions_per_day
        ):
            raise VerificationRateLimitError(
                "Daily verification submission limit reached. Try again later.",
            )

    def require_approved(
        self,
        user_id: int,
        verification_type: str,
        *,
        listing_id: int | None = None,
    ) -> None:
        if verification_type == "phone":
            if not self.phone_status(user_id).verified:
                raise VerificationRequiredError(
                    "Verify your account phone number before continuing.",
                )
            return
        request = self._requests.latest_for_subject(
            user_id,
            verification_type,
            listing_id,
        )
        if (
            request is None
            or request.status != self.APPROVED
            or request.expires_at is None
            or self._as_utc(request.expires_at) <= self._now()
        ):
            raise VerificationRequiredError(
                f"Active {verification_type.replace('_', ' ')} verification is required.",
            )

    def require_tenant_enquiry_verification(self, tenant_id: int) -> None:
        self.require_approved(tenant_id, "phone")
        self.require_approved(tenant_id, "tenant_identity")

    def require_landlord_listing_verification(
        self,
        landlord_id: int,
        listing_id: int,
    ) -> None:
        self.require_approved(landlord_id, "phone")
        self.require_approved(landlord_id, "landlord_identity")
        self.require_approved(
            landlord_id,
            "property_authorization",
            listing_id=listing_id,
        )

    def _require_role_for_type(
        self,
        user_id: int,
        verification_type: str,
    ) -> None:
        role_names = {
            role.name for role in self._roles.list_for_user(user_id)
        }
        required_role = (
            "tenant"
            if verification_type == "tenant_identity"
            else "landlord"
        )
        if required_role not in role_names:
            raise VerificationRoleError(
                "This verification type is not available for your account role.",
            )

    def _get_admin_request(self, request_id: int) -> TrustVerificationRequest:
        request = self._requests.get_for_admin(request_id)
        if request is None:
            raise VerificationRequestNotFoundError(
                "Verification request does not exist.",
            )
        return request

    @staticmethod
    def _valid_evidence(content: bytes, content_type: str) -> bool:
        if not content or len(content) > 10 * 1024 * 1024:
            return False
        signatures = {
            "application/pdf": content.startswith(b"%PDF-"),
            "image/jpeg": content.startswith(b"\xff\xd8\xff"),
            "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        }
        return signatures.get(content_type, False)

    @classmethod
    def _user_response(
        cls,
        request: TrustVerificationRequest,
    ) -> VerificationRequestResponse:
        response = VerificationRequestResponse.model_validate(request)
        if (
            request.status == cls.APPROVED
            and request.expires_at is not None
            and cls._as_utc(request.expires_at) <= cls._now()
        ):
            return response.model_copy(update={"status": cls.EXPIRED})
        return response

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )

    @staticmethod
    def _matches_registered_phone(phone_no: str, lookup_hash: str) -> bool:
        try:
            return phone_lookup_hash(normalize_phone_number(phone_no)) == lookup_hash
        except ValueError:
            return False

    def _commit(self) -> None:
        try:
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            self._raise_duplicate_submission(exc)
        except SQLAlchemyError:
            self._db.rollback()
            raise

    @classmethod
    def _raise_duplicate_submission(cls, error: IntegrityError) -> None:
        constraint_name = getattr(
            getattr(error.orig, "diag", None),
            "constraint_name",
            None,
        )
        if constraint_name in cls.ACTIVE_REQUEST_CONSTRAINTS:
            raise VerificationSubmissionStateError(
                "A verification request is already awaiting action.",
            ) from error
        raise error

    @classmethod
    def _public_status(
        cls,
        request: TrustVerificationRequest | _VerificationTrustState | None,
    ) -> PublicTrustStatus:
        if request is None:
            return "unverified"
        if request.status == cls.APPROVED:
            if (
                request.expires_at is None
                or cls._as_utc(request.expires_at) > cls._now()
            ):
                return "verified"
            return "expired"
        if request.status in {cls.PENDING, cls.NEEDS_INFORMATION}:
            return "under_review"
        if request.status == cls.REJECTED:
            return "rejected"
        if request.status == cls.EXPIRED:
            return "expired"
        return "unverified"

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
