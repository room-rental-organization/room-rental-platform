import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.trust_verification import (
    admin_evidence_dependency,
    admin_review_dependency,
    get_trust_verification_service,
    get_whatsapp_service,
    verification_user_dependency,
    landlord_dependency,
)
from app.api.v1.router import api_router
from app.models.role import Role
from app.models.user import User
from app.schemas.trust_verification import (
    AdminVerificationEvidenceResponse,
    AdminVerificationRequestResponse,
    PublicLandlordTrustResponse,
    VerificationRequestResponse,
)


class TrustVerificationEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(api_router)
        self.service = Mock()
        self.whatsapp_service = Mock()
        self.landlord = User(
            user_id=8,
            phone_no="+27123456789",
            phone_verified_at=datetime(2026, 11, 24),
        )
        self.admin = User(user_id=4)
        self.app.dependency_overrides[get_trust_verification_service] = (
            lambda: self.service
        )
        self.app.dependency_overrides[get_whatsapp_service] = (
            lambda: self.whatsapp_service
        )
        self.app.dependency_overrides[verification_user_dependency] = (
            lambda: self.landlord
        )
        self.app.dependency_overrides[admin_evidence_dependency] = (
            lambda: self.admin
        )
        self.app.dependency_overrides[admin_review_dependency] = (
            lambda: self.admin
        )
        self.app.dependency_overrides[landlord_dependency] = lambda: self.landlord
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    def test_landlord_submission_uses_authenticated_user_and_hides_statement(self) -> None:
        self.service.submit.return_value = VerificationRequestResponse(
            request_id=11,
            verification_type="landlord_identity",
            listing_id=None,
            status="pending",
            decision_reason=None,
            expires_at=None,
            submitted_at=datetime(2026, 11, 24),
            updated_at=datetime(2026, 11, 24),
        )

        response = self.client.post(
            "/api/v1/users/me/trust-verifications",
            json={
                "verification_type": "landlord_identity",
                "evidence_statement": "I can present identity evidence securely.",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("evidence_statement", response.json())
        self.assertEqual(self.service.submit.call_args.args[0], 8)

    def test_property_authorization_requires_listing_id(self) -> None:
        response = self.client.post(
            "/api/v1/users/me/trust-verifications",
            json={
                "verification_type": "property_authorization",
                "evidence_statement": "I have permission to advertise the home.",
            },
        )

        self.assertEqual(response.status_code, 422)
        self.service.submit.assert_not_called()

    def test_admin_can_review_request_and_record_reason(self) -> None:
        self.service.decide.return_value = AdminVerificationRequestResponse(
            request_id=11,
            user_id=8,
            verification_type="landlord_identity",
            listing_id=None,
            status="approved",
            evidence_statement="I can present identity evidence securely.",
            decision_reason="Checked using approved secure process.",
            expires_at=None,
            submitted_at=datetime(2026, 11, 24),
            updated_at=datetime(2026, 11, 24),
        )

        response = self.client.post(
            "/api/v1/admin/trust-verifications/11/decision",
            json={
                "action": "approve",
                "reason": "Checked using approved secure process.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("evidence_statement", response.json())
        self.service.decide.assert_called_once()
        self.assertEqual(self.service.decide.call_args.args[1], 4)

    def test_admin_route_rejects_non_admin_role(self) -> None:
        self.app.dependency_overrides.pop(admin_review_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(user_id=7)
        roles = Mock()
        roles.list_for_user.return_value = [Role(role_id=3, name="tenant")]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=roles,
        ):
            response = self.client.get("/api/v1/admin/trust-verifications")

        self.assertEqual(response.status_code, 403)
        self.service.list_for_admin.assert_not_called()

    def test_account_phone_verification_does_not_expose_phone_or_code(self) -> None:
        response = self.client.post(
            "/api/v1/users/me/phone-verification",
            json={"consent": True},
        )

        self.assertEqual(response.status_code, 202)
        self.assertNotIn(self.landlord.phone_no, response.text)
        self.assertNotIn("code", response.text.casefold())
        self.whatsapp_service.start_verification.assert_called_once_with(
            8,
            self.landlord.phone_no,
        )

    def test_evidence_upload_returns_metadata_without_document_content(self) -> None:
        self.service.add_evidence.return_value = AdminVerificationEvidenceResponse(
            evidence_id=31,
            content_type="application/pdf",
            file_size_bytes=17,
            uploaded_at=datetime(2026, 11, 24),
        )

        response = self.client.post(
            "/api/v1/users/me/trust-verifications/11/evidence",
            files={
                "document": (
                    "identity.pdf",
                    b"%PDF-1.7 sample",
                    "application/pdf",
                ),
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["evidence_id"], 31)
        self.assertNotIn("document_url", response.json())
        self.assertNotIn("encrypted_content", response.json())
        self.service.add_evidence.assert_called_once_with(
            11,
            8,
            b"%PDF-1.7 sample",
            "application/pdf",
        )

    def test_admin_evidence_route_rejects_non_admin(self) -> None:
        self.app.dependency_overrides.pop(admin_evidence_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(user_id=7)
        roles = Mock()
        roles.list_for_user.return_value = [Role(role_id=3, name="tenant")]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=roles,
        ):
            response = self.client.get(
                "/api/v1/admin/trust-verifications/11/evidence",
            )

        self.assertEqual(response.status_code, 403)
        self.service.list_evidence_for_admin.assert_not_called()

    def test_admin_evidence_download_is_uncached_attachment(self) -> None:
        self.service.download_evidence_for_admin.return_value = (
            b"%PDF-1.7 sample",
            "application/pdf",
        )

        response = self.client.get(
            "/api/v1/admin/trust-verifications/11/evidence/31",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"%PDF-1.7 sample")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("attachment", response.headers["content-disposition"])
        self.service.download_evidence_for_admin.assert_called_once_with(
            11,
            31,
            4,
        )

    def test_invalid_account_phone_maps_to_validation_error(self) -> None:
        self.whatsapp_service.start_verification.side_effect = ValueError(
            "Invalid account phone.",
        )

        response = self.client.post(
            "/api/v1/users/me/phone-verification",
            json={"consent": True},
        )

        self.assertEqual(response.status_code, 422)
        self.assertNotIn(self.landlord.phone_no, response.text)

    def test_owner_trust_endpoint_returns_safe_status_only(self) -> None:
        self.service.trust_for_owned_listing.return_value = (
            PublicLandlordTrustResponse(
                phone_verified=True,
                phone_status="verified",
                phone_confirmed_at=datetime(2025, 1, 1),
                identity_status="unverified",
                property_authorization_status="under_review",
                identity_confirmed_at=None,
                property_authorization_confirmed_at=None,
                listing_moderation_status="approved",
                listing_moderated_at=datetime(2025, 1, 1),
                listing_updated_at=datetime(2025, 1, 2),
                verification_disclaimer="Checks are not guarantees.",
                active_listing_count=2,
                account_created_at=datetime(2025, 1, 1),
            )
        )

        response = self.client.get("/api/v1/listings/12/trust")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["property_authorization_status"], "under_review")
        self.assertEqual(response.json()["listing_moderation_status"], "approved")
        for sensitive_field in (
            "phone_no",
            "identity_number",
            "evidence_statement",
            "decision_reason",
        ):
            self.assertNotIn(sensitive_field, response.json())

    def test_trust_summary_requires_sign_in(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)

        response = self.client.get("/api/v1/listings/12/trust")

        self.assertEqual(response.status_code, 401)
        self.service.trust_for_owned_listing.assert_not_called()

    def test_trust_summary_rejects_tenants_and_admins(self) -> None:
        self.app.dependency_overrides.pop(landlord_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(user_id=7)
        for role in ("tenant", "admin"):
            with self.subTest(role=role):
                roles = Mock()
                roles.list_for_user.return_value = [Role(role_id=3, name=role)]
                with patch("app.api.dependencies.RoleRepository", return_value=roles):
                    response = self.client.get("/api/v1/listings/12/trust")
                self.assertEqual(response.status_code, 403)
        self.service.trust_for_owned_listing.assert_not_called()

    def test_trust_summary_hides_other_landlords_listings(self) -> None:
        self.service.trust_for_owned_listing.return_value = None

        response = self.client.get("/api/v1/listings/12/trust")

        self.assertEqual(response.status_code, 404)
        self.service.trust_for_owned_listing.assert_called_once_with(12, 8)


if __name__ == "__main__":
    unittest.main()
