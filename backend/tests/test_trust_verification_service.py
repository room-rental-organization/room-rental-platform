import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.trust_verification import TrustVerificationRequest
from app.models.user import User
from app.schemas.trust_verification import (
    AccountPhoneVerificationStatusResponse,
    VerificationDecisionRequest,
    VerificationResubmissionRequest,
    VerificationSubmissionRequest,
)
from app.services.trust_verification_service import (
    TrustVerificationService,
    VerificationListingError,
    VerificationRateLimitError,
    VerificationRequestNotFoundError,
    VerificationRoleError,
    VerificationSubmissionStateError,
)


class TrustVerificationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        monitor_patch.start()
        self.addCleanup(monitor_patch.stop)
        self.settings = SimpleNamespace(
            trust_verification_max_submissions_per_day=5,
            verification_pending_expiry_days=90,
            verification_validity_days=365,
            verification_evidence_retention_days=30,
        )
        with patch(
            "app.services.trust_verification_service.get_settings",
            return_value=self.settings,
        ):
            self.service = TrustVerificationService(self.db)
        self.requests = Mock()
        self.listings = Mock()
        self.service._requests = self.requests
        self.service._listings = self.listings
        self.service._roles = Mock()
        self.service._roles.list_for_user.return_value = [
            SimpleNamespace(name="landlord"),
        ]
        self.service._public_listings = Mock()
        self.listings.get_latest_moderation_record.return_value = None
        self.requests.count_submissions_since.return_value = 0
        self.requests.latest_for_subject.return_value = None
        self.requests.list_evidence.return_value = []
        actor_role_patch = patch(
            "app.services.trust_verification_service.actor_role_for_user",
            return_value="landlord",
        )
        actor_role_patch.start()
        self.addCleanup(actor_role_patch.stop)

    def test_submit_landlord_identity_request_keeps_statement_private(self) -> None:
        now = datetime.now(timezone.utc)

        def assign_id(request: TrustVerificationRequest) -> TrustVerificationRequest:
            request.request_id = 12
            request.submitted_at = now
            request.updated_at = now
            return request

        self.requests.add.side_effect = assign_id
        result = self.service.submit(
            7,
            VerificationSubmissionRequest(
                verification_type="landlord_identity",
                evidence_statement="I can present identity evidence securely.",
            ),
        )

        self.assertEqual(result.status, "pending")
        self.assertEqual(result.request_id, 12)
        self.assertLess(
            abs(
                (
                    result.expires_at
                    - (now + timedelta(days=90))
                ).total_seconds()
            ),
            1,
        )
        self.assertFalse(hasattr(result, "evidence_statement"))
        self.requests.add_history.assert_called_once_with(12, 7, "submitted")
        self.db.commit.assert_called_once()

    def test_tenant_identity_submission_starts_pending(self) -> None:
        now = datetime.now(timezone.utc)
        self.service._roles.list_for_user.return_value = [
            SimpleNamespace(name="tenant"),
        ]

        def assign_id(request: TrustVerificationRequest) -> None:
            request.request_id = 13
            request.submitted_at = now
            request.updated_at = now

        self.requests.add.side_effect = assign_id
        result = self.service.submit(
            7,
            VerificationSubmissionRequest(
                verification_type="tenant_identity",
                evidence_statement="I can provide identity evidence securely.",
            ),
        )

        self.assertEqual(result.status, "pending")
        self.assertEqual(result.verification_type, "tenant_identity")
        self.assertEqual(result.request_id, 13)
        self.assertAlmostEqual(
            result.expires_at.timestamp(),
            (now + timedelta(days=90)).timestamp(),
            delta=1,
        )
        self.requests.add_history.assert_called_once_with(13, 7, "submitted")

    def test_property_authorization_requires_landlord_listing_ownership(self) -> None:
        self.listings.get_owned.return_value = None

        with self.assertRaises(VerificationListingError):
            self.service.submit(
                7,
                VerificationSubmissionRequest(
                    verification_type="property_authorization",
                    listing_id=24,
                    evidence_statement="I have authority to advertise this room.",
                ),
            )

        self.requests.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_property_authorization_submission_starts_pending_for_owned_listing(
        self,
    ) -> None:
        now = datetime.now(timezone.utc)
        self.listings.get_owned.return_value = SimpleNamespace(status="active")

        def assign_id(request: TrustVerificationRequest) -> None:
            request.request_id = 14
            request.submitted_at = now
            request.updated_at = now

        self.requests.add.side_effect = assign_id
        result = self.service.submit(
            7,
            VerificationSubmissionRequest(
                verification_type="property_authorization",
                listing_id=24,
                evidence_statement="I am authorized to advertise this property.",
            ),
        )

        self.assertEqual(result.status, "pending")
        self.assertEqual(result.verification_type, "property_authorization")
        self.assertEqual(result.listing_id, 24)
        self.requests.add_history.assert_called_once_with(14, 7, "submitted")

    def test_duplicate_pending_request_is_rejected(self) -> None:
        self.requests.latest_for_subject.return_value = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="I can present identity evidence securely.",
        )

        with self.assertRaises(VerificationSubmissionStateError):
            self.service.submit(
                7,
                VerificationSubmissionRequest(
                    verification_type="landlord_identity",
                    evidence_statement="I can present identity evidence securely.",
                ),
            )

        self.requests.add.assert_not_called()

    def test_daily_submission_limit_counts_resubmission_events(self) -> None:
        self.requests.count_submissions_since.return_value = 5

        with self.assertRaises(VerificationRateLimitError):
            self.service.submit(
                7,
                VerificationSubmissionRequest(
                    verification_type="landlord_identity",
                    evidence_statement="I can present identity evidence securely.",
                ),
            )

        self.requests.add.assert_not_called()

    def test_resubmission_is_owner_scoped(self) -> None:
        self.requests.get_for_user.return_value = None

        with self.assertRaises(VerificationRequestNotFoundError):
            self.service.resubmit(
                5,
                7,
                VerificationResubmissionRequest(
                    evidence_statement="Updated evidence will be shown securely.",
                ),
            )

        self.requests.get_for_user.assert_called_once_with(
            5,
            7,
            for_update=True,
        )
        self.db.commit.assert_not_called()

    def test_rejected_request_can_be_resubmitted_with_audit_history(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="rejected",
            evidence_statement="Previous statement.",
            decision_reason="Please provide a clearer statement.",
            submitted_at=now - timedelta(days=1),
            updated_at=now - timedelta(days=1),
        )
        self.requests.get_for_user.return_value = request

        result = self.service.resubmit(
            5,
            7,
            VerificationResubmissionRequest(
                evidence_statement="Updated evidence will be shown securely.",
            ),
        )

        self.assertEqual(result.status, "pending")
        self.assertIsNone(result.decision_reason)
        self.assertEqual(
            request.evidence_statement,
            "Updated evidence will be shown securely.",
        )
        self.requests.add_history.assert_called_once_with(5, 7, "resubmitted")
        self.db.commit.assert_called_once()

    def test_admin_approval_expires_property_authorization_and_is_audited(self) -> None:
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            listing_id=24,
            verification_type="property_authorization",
            status="pending",
            evidence_statement="I have authority to advertise this room.",
            submitted_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        self.requests.get_for_admin.return_value = request
        self.requests.list_evidence.return_value = [Mock()]

        result = self.service.decide(
            5,
            2,
            VerificationDecisionRequest(
                action="approve",
                reason="Authority checked through secure manual review.",
            ),
        )

        self.assertEqual(result.status, "approved")
        self.assertIsNotNone(result.expires_at)
        self.assertEqual(result.reviewer_user_id, 2)
        self.assertEqual(result.reviewed_at, request.updated_at)
        self.assertEqual(request.expires_at - request.updated_at, timedelta(days=365))
        self.requests.add_history.assert_called_once_with(
            5,
            2,
            "approved",
            "Authority checked through secure manual review.",
        )
        self.db.commit.assert_called_once()

    def test_expired_pending_request_cannot_be_approved(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Identity review request.",
            expires_at=now - timedelta(seconds=1),
        )
        self.requests.get_for_admin.return_value = request
        self.requests.list_evidence.return_value = [Mock()]

        with self.assertRaises(VerificationSubmissionStateError):
            self.service.decide(
                5,
                2,
                VerificationDecisionRequest(
                    action="approve",
                    reason="Identity reviewed through secure process.",
                ),
            )

        self.assertEqual(request.status, "expired")
        self.requests.add_history.assert_called_once_with(
            5,
            None,
            "expired",
            actor_type="system",
        )
        self.requests.set_evidence_retention_if_unset.assert_called_once()
        self.db.commit.assert_called_once()

    def test_admin_rejection_records_reviewer_reason_and_review_time(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Identity review request.",
            submitted_at=now,
            updated_at=now,
        )
        self.requests.get_for_admin.return_value = request
        self.requests.list_evidence.return_value = [Mock()]

        result = self.service.decide(
            5,
            2,
            VerificationDecisionRequest(
                action="reject",
                reason="The submitted evidence could not be verified.",
            ),
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.reviewer_user_id, 2)
        self.assertIsNotNone(result.reviewed_at)
        self.assertEqual(
            result.decision_reason,
            "The submitted evidence could not be verified.",
        )
        self.assertIsNone(result.expires_at)
        self.requests.add_history.assert_called_once_with(
            5,
            2,
            "rejected",
            "The submitted evidence could not be verified.",
        )

    def test_information_request_remains_resubmittable_and_expires(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Identity review request.",
            submitted_at=now,
            updated_at=now,
        )
        self.requests.get_for_admin.return_value = request
        self.requests.list_evidence.return_value = [Mock()]

        result = self.service.decide(
            5,
            2,
            VerificationDecisionRequest(
                action="request_information",
                reason="Please provide a clearer document image.",
            ),
        )

        self.assertEqual(result.status, "needs_information")
        self.assertEqual(result.reviewer_user_id, 2)
        self.assertIsNotNone(result.reviewed_at)
        self.assertIsNotNone(result.expires_at)
        self.assertLess(
            abs(
                (
                    result.expires_at
                    - (result.reviewed_at + timedelta(days=90))
                ).total_seconds()
            ),
            1,
        )
        self.requests.add_history.assert_called_once_with(
            5,
            2,
            "information_requested",
            "Please provide a clearer document image.",
        )

    def test_public_summary_exposes_status_but_not_private_statement(self) -> None:
        now = datetime.now(timezone.utc)
        landlord = User(
            user_id=7,
            full_name="Landlord",
            phone_no="+27123456789",
            email="landlord@example.test",
            created_at=now,
            phone_verified_at=now,
            phone_verified_expires_at=now + timedelta(days=365),
        )
        listing = Listing(
            listing_id=24,
            landlord_id=7,
            area_id=3,
            title="Room",
            description="A room description",
            room_type="single_room",
            monthly_rent=4000,
            deposit_amount=4000,
            address="A street",
            date_available=now.date(),
            status="active",
            created_at=now,
            updated_at=now,
        )
        identity = TrustVerificationRequest(
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Private applicant statement.",
        )
        property_request = TrustVerificationRequest(
            user_id=7,
            listing_id=24,
            verification_type="property_authorization",
            status="approved",
            evidence_statement="Private property statement.",
            reviewed_at=now,
            expires_at=now + timedelta(days=10),
        )
        moderation = ListingModeration(
            moderation_id=2,
            listing_id=24,
            admin_id=4,
            decision="approved",
            decided_at=now,
        )
        self.service._public_listings.get_public_listing.return_value = Mock()
        self.requests.get_listing.return_value = listing
        self.listings.get_owned.return_value = listing
        self.db.get.side_effect = [landlord, landlord, None]
        self.requests.latest_for_subject.side_effect = [
            identity,
            property_request,
        ]
        self.requests.count_active_listings.return_value = 2
        self.listings.get_latest_moderation_record.return_value = moderation

        result = self.service.trust_for_owned_listing(24, 7)

        self.assertEqual(result.phone_status, "verified")
        self.assertEqual(result.identity_status, "under_review")
        self.assertEqual(
            result.property_authorization_status,
            "verified",
        )
        self.assertEqual(result.listing_moderation_status, "approved")
        self.assertEqual(result.property_authorization_confirmed_at, now)
        self.assertEqual(result.active_listing_count, 2)
        self.assertFalse(hasattr(result, "evidence_statement"))
        self.listings.get_owned.assert_called_once_with(24, 7)

    def test_trust_summary_rejects_a_listing_owned_by_someone_else(self) -> None:
        self.listings.get_owned.return_value = None

        result = self.service.trust_for_owned_listing(24, 99)

        self.assertIsNone(result)
        self.listings.get_owned.assert_called_once_with(24, 99)
        self.db.get.assert_not_called()
        self.requests.latest_for_subject.assert_not_called()

    def test_expired_identity_is_not_reported_as_verified(self) -> None:
        request = TrustVerificationRequest(
            user_id=7,
            verification_type="tenant_identity",
            status="approved",
            reviewed_at=datetime.now(timezone.utc) - timedelta(days=366),
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )

        self.assertEqual(
            self.service._public_status(request),
            "expired",
        )

    def test_expired_property_authorization_is_not_reported_as_verified(
        self,
    ) -> None:
        request = TrustVerificationRequest(
            user_id=7,
            listing_id=24,
            verification_type="property_authorization",
            status="approved",
            reviewed_at=datetime.now(timezone.utc) - timedelta(days=366),
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )

        self.assertEqual(
            self.service._public_status(request),
            "expired",
        )

    def test_active_approved_identity_is_reported_as_verified(self) -> None:
        request = TrustVerificationRequest(
            user_id=7,
            verification_type="landlord_identity",
            status="approved",
            reviewed_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )

        self.assertEqual(
            self.service._public_status(request),
            "verified",
        )

    def test_restored_listing_is_reported_as_approved_moderation(self) -> None:
        restored = ListingModeration(
            moderation_id=9,
            listing_id=24,
            admin_id=4,
            decision="restored",
            decided_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        )

        values = self.service._public_listing_trust_values(
            SimpleNamespace(updated_at=datetime(2026, 12, 1)),
            phone_status="unverified",
            phone_confirmed_at=None,
            identity=None,
            identity_status="unverified",
            property_authorization=None,
            property_status="unverified",
            moderation=restored,
        )

        self.assertEqual(values["listing_moderation_status"], "approved")

    def test_tenant_identity_requires_tenant_role(self) -> None:
        self.service._roles.list_for_user.return_value = [
            SimpleNamespace(name="landlord"),
        ]

        with self.assertRaises(VerificationRoleError):
            self.service.submit(
                7,
                VerificationSubmissionRequest(
                    verification_type="tenant_identity",
                    evidence_statement="I can provide identity evidence securely.",
                ),
            )

        self.requests.add.assert_not_called()

    def test_tenant_enquiry_gate_requires_phone_and_identity_approval(self) -> None:
        identity = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="tenant_identity",
            status="approved",
            evidence_statement="Identity reviewed.",
            expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        )
        self.requests.latest_for_subject.return_value = identity
        self.service.phone_status = Mock(
            return_value=AccountPhoneVerificationStatusResponse(
                verified=True,
                status="approved",
            ),
        )

        self.service.require_tenant_enquiry_verification(7)

        self.service.phone_status.assert_called_once_with(7)
        self.requests.latest_for_subject.assert_called_once_with(
            7,
            "tenant_identity",
            None,
        )

    def test_expired_phone_verification_is_not_active(self) -> None:
        now = datetime.now(timezone.utc)
        user = User(
            user_id=7,
            full_name="Tenant",
            phone_no="+27123456789",
            email="tenant@example.test",
            created_at=now - timedelta(days=400),
            phone_verified_at=now - timedelta(days=366),
            phone_verified_expires_at=now - timedelta(days=1),
        )
        self.db.get.side_effect = [user, None]

        result = self.service.phone_status(7)

        self.assertFalse(result.verified)
        self.assertEqual(result.status, "expired")
        self.assertEqual(result.reviewed_at, user.phone_verified_at)

    def test_expired_approval_records_system_event(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="approved",
            evidence_statement="Identity reviewed.",
            expires_at=now - timedelta(seconds=1),
        )
        self.requests.list_due_for_expiry.return_value = [request]
        self.requests.list_due_evidence_purge.return_value = []

        count = self.service.expire_due_verifications(now=now)

        self.assertEqual(count, 1)
        self.assertEqual(request.status, "expired")
        self.requests.add_history.assert_called_once_with(
            5,
            None,
            "expired",
            actor_type="system",
        )
        self.db.commit.assert_called_once()

    def test_expired_evidence_is_purged_and_audited(self) -> None:
        now = datetime.now(timezone.utc)
        evidence = SimpleNamespace(
            evidence_id=19,
            request_id=5,
            encrypted_content=b"encrypted document",
            deleted_at=None,
        )
        self.requests.list_due_for_expiry.return_value = []
        self.requests.list_due_evidence_purge.return_value = [evidence]

        self.service.expire_due_verifications(now=now)

        self.assertIsNone(evidence.encrypted_content)
        self.assertEqual(evidence.deleted_at, now)
        self.requests.add_history.assert_called_once_with(
            5,
            None,
            "evidence_purged",
            "1 evidence file(s) purged after retention.",
            actor_type="system",
        )
        self.db.commit.assert_called_once()

    def test_unreviewed_expiry_starts_evidence_retention(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="needs_information",
            evidence_statement="Updated information requested.",
            expires_at=now - timedelta(seconds=1),
        )
        self.requests.list_due_for_expiry.return_value = [request]
        self.requests.list_due_evidence_purge.return_value = []

        self.service.expire_due_verifications(now=now)

        self.assertEqual(request.status, "expired")
        self.requests.set_evidence_retention_if_unset.assert_called_once_with(
            5,
            now + timedelta(days=30),
        )
        self.requests.add_history.assert_called_once_with(
            5,
            None,
            "expired",
            actor_type="system",
        )

    @patch(
        "app.services.trust_verification_service.encrypt_evidence",
        return_value=b"encrypted-content",
    )
    def test_evidence_is_encrypted_and_not_returned_in_metadata(
        self,
        encrypt_evidence: Mock,
    ) -> None:
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Identity review request.",
        )
        self.requests.get_for_user.return_value = request
        self.requests.list_evidence.return_value = []
        self.db.add.side_effect = lambda evidence: setattr(
            evidence,
            "evidence_id",
            19,
        )

        result = self.service.add_evidence(
            5,
            7,
            b"%PDF-1.7 safe sample",
            "application/pdf",
        )

        stored = next(
            call.args[0]
            for call in self.db.add.call_args_list
            if hasattr(call.args[0], "encrypted_content")
        )
        encrypt_evidence.assert_called_once_with(
            5,
            b"%PDF-1.7 safe sample",
        )
        self.assertEqual(stored.encrypted_content, b"encrypted-content")
        self.assertNotIn(b"safe sample", stored.encrypted_content)
        self.assertFalse(hasattr(result, "encrypted_content"))
        self.assertFalse(hasattr(result, "document_url"))

    def test_evidence_upload_is_owner_scoped(self) -> None:
        self.requests.get_for_user.return_value = None

        with self.assertRaises(VerificationRequestNotFoundError):
            self.service.add_evidence(
                5,
                7,
                b"%PDF-1.7 safe sample",
                "application/pdf",
            )

        self.db.add.assert_not_called()

    @patch(
        "app.services.trust_verification_service.decrypt_evidence",
        return_value=b"%PDF-1.7 sample",
    )
    def test_admin_evidence_download_records_audit_event(
        self,
        decrypt_evidence: Mock,
    ) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="pending",
            evidence_statement="Identity review request.",
        )
        evidence = SimpleNamespace(
            evidence_id=19,
            request_id=5,
            content_type="application/pdf",
            encrypted_content=b"ciphertext",
            retention_until=now + timedelta(days=1),
            deleted_at=None,
        )
        self.requests.get_for_admin.return_value = request
        self.requests.get_evidence.return_value = evidence

        content, content_type = self.service.download_evidence_for_admin(
            5,
            19,
            2,
        )

        self.assertEqual(content, b"%PDF-1.7 sample")
        self.assertEqual(content_type, "application/pdf")
        decrypt_evidence.assert_called_once_with(5, b"ciphertext")
        self.requests.add_history.assert_called_once_with(
            5,
            2,
            "evidence_accessed",
            "Evidence #19 downloaded.",
        )
        self.db.commit.assert_called_once()

    def test_expired_identity_can_be_resubmitted(self) -> None:
        now = datetime.now(timezone.utc)
        request = TrustVerificationRequest(
            request_id=5,
            user_id=7,
            verification_type="landlord_identity",
            status="approved",
            evidence_statement="Previous identity review.",
            expires_at=now - timedelta(seconds=1),
            submitted_at=now - timedelta(days=366),
            updated_at=now - timedelta(days=366),
        )
        self.requests.get_for_user.return_value = request

        result = self.service.resubmit(
            5,
            7,
            VerificationResubmissionRequest(
                evidence_statement="Updated identity information for review.",
            ),
        )

        self.assertEqual(result.status, "pending")
        self.assertIsNotNone(result.expires_at)
        self.assertLess(
            abs(
                (
                    result.expires_at
                    - (now + timedelta(days=90))
                ).total_seconds()
            ),
            1,
        )
        self.assertTrue(
            any(
                call.args[2] == "expired"
                for call in self.requests.add_history.call_args_list
            ),
        )
        self.assertTrue(
            any(
                call.args[2] == "resubmitted"
                for call in self.requests.add_history.call_args_list
            ),
        )


if __name__ == "__main__":
    unittest.main()
