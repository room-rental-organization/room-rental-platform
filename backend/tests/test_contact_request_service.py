import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.models.contact_request import ContactRequest
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.services.contact_request_service import (
    ContactRequestDuplicateError,
    ContactRequestForbiddenError,
    ContactRequestListingUnavailableError,
    ContactRequestMatchAttributionError,
    ContactRequestNotFoundError,
    ContactRequestService,
    ContactRequestStateError,
    ContactRequestVerificationRequiredError,
)
from app.services.trust_verification_service import VerificationRequiredError


class ContactRequestServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        monitor_patch.start()
        self.addCleanup(monitor_patch.stop)
        self.service = ContactRequestService(self.db)
        self.service._verification = Mock()
        self.requests = Mock()
        self.requests.get_pending_for_tenant_listing.return_value = None
        self.requests.add_history.return_value = SimpleNamespace(history_id=77)
        self.service._requests = self.requests
        self.conversations = Mock()
        self.service._conversations = self.conversations
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = Mock(landlord_id=8)
        self.service._vacancies = Mock()
        self.service._vacancies.get_open_for_listing.return_value = None
        self.leads = Mock()
        self.service._leads = self.leads

    def test_create_request_starts_pending_for_public_listing(self) -> None:
        def add_contact_request(contact_request: ContactRequest) -> None:
            contact_request.request_id = 5

        self.requests.add.side_effect = add_contact_request
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            result = self.service.create_request(tenant_id=6, listing_id=14)

        self.assertEqual(result.status, "pending")
        self.assertEqual(result.tenant_id, 6)
        self.assertEqual(result.listing_id, 14)
        self.requests.add.assert_called_once()
        self.conversations.create_for_contact_request.assert_called_once_with(
            5,
            6,
            8,
        )
        self.leads.ensure_for_contact_request.assert_called_once()
        lead_kwargs = self.leads.ensure_for_contact_request.call_args.kwargs
        self.assertEqual(
            {
                "contact_request_id": lead_kwargs["contact_request_id"],
                "tenant_id": lead_kwargs["tenant_id"],
                "landlord_id": lead_kwargs["landlord_id"],
                "listing_id": lead_kwargs["listing_id"],
            },
            {
                "contact_request_id": 5,
                "tenant_id": 6,
                "landlord_id": 8,
                "listing_id": 14,
            },
        )
        outbox_event = next(
            added
            for added in (
                call.args[0] for call in self.db.add.call_args_list
            )
            if isinstance(added, NotificationOutboxEvent)
        )
        self.assertIsInstance(outbox_event, NotificationOutboxEvent)
        self.assertEqual(outbox_event.event_type, "enquiry_updated")
        self.assertEqual(outbox_event.contact_request_history_id, 77)
        self.service._verification.require_tenant_enquiry_verification.assert_called_once_with(
            6,
        )
        self.db.commit.assert_called_once()

    def test_create_request_rejects_another_tenants_match_attribution(self) -> None:
        self.db.get.return_value = SimpleNamespace(
            tenant_id=7,
            vacancy_id=31,
            exposed_at=datetime.now(),
        )
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(ContactRequestMatchAttributionError):
                self.service.create_request(
                    tenant_id=6,
                    listing_id=14,
                    match_exposure_id=801,
                )

        self.requests.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_create_request_requires_tenant_verification(self) -> None:
        self.service._verification.require_tenant_enquiry_verification.side_effect = (
            VerificationRequiredError("Tenant verification is required.")
        )
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(
                ContactRequestVerificationRequiredError,
            ):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.requests.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_create_request_and_lead_link_to_the_open_vacancy(self) -> None:
        self.service._vacancies.get_open_for_listing.return_value = Mock(
            vacancy_id=31,
        )

        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )
            result = self.service.create_request(tenant_id=6, listing_id=14)

        self.assertEqual(result.vacancy_id, 31)
        lead_kwargs = self.leads.ensure_for_contact_request.call_args.kwargs
        self.assertEqual(lead_kwargs["vacancy_id"], 31)

    def test_create_request_rejects_an_existing_pending_request(self) -> None:
        self.requests.get_pending_for_tenant_listing.return_value = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(ContactRequestDuplicateError):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.requests.add.assert_not_called()
        self.conversations.create_for_contact_request.assert_not_called()
        self.leads.ensure_for_contact_request.assert_not_called()
        self.db.commit.assert_called_once()

    def test_concurrent_duplicate_request_is_mapped_after_unique_violation(
        self,
    ) -> None:
        pending_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_pending_for_tenant_listing.side_effect = [
            None,
            pending_request,
        ]
        self.requests.add.side_effect = IntegrityError(
            "insert contact request",
            {},
            Exception("unique pending request"),
        )

        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(ContactRequestDuplicateError):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.db.rollback.assert_called_once()
        self.conversations.create_for_contact_request.assert_not_called()
        self.leads.ensure_for_contact_request.assert_not_called()

    def test_create_request_rejects_landlord_own_listing(self) -> None:
        self.service._listings.get_by_id.return_value = Mock(landlord_id=6)
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(ContactRequestForbiddenError):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.requests.add.assert_not_called()
        self.conversations.create_for_contact_request.assert_not_called()
        self.db.commit.assert_not_called()

    def test_create_request_rejects_non_public_listing(self) -> None:
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = None

            with self.assertRaises(ContactRequestListingUnavailableError):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.requests.add.assert_not_called()
        self.conversations.create_for_contact_request.assert_not_called()
        self.db.commit.assert_not_called()

    def test_create_request_rolls_back_database_failure(self) -> None:
        self.requests.add.side_effect = SQLAlchemyError("database failure")
        with patch(
            "app.services.contact_request_service.ListingService"
        ) as listing_service:
            listing_service.return_value.get_public_listing.return_value = (
                object()
            )

            with self.assertRaises(SQLAlchemyError):
                self.service.create_request(tenant_id=6, listing_id=14)

        self.db.rollback.assert_called_once()

    def test_list_requests_uses_tenant_id(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.list_for_tenant.return_value = [contact_request]

        result = self.service.list_for_tenant(6)

        self.assertEqual(result, [contact_request])
        self.requests.list_for_tenant.assert_called_once_with(6)

    def test_list_received_requests_uses_landlord_id(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.list_for_landlord.return_value = [contact_request]

        result = self.service.list_for_landlord(8)

        self.assertEqual(result, [contact_request])
        self.requests.list_for_landlord.assert_called_once_with(8)

    def test_list_received_requests_includes_conversation_safe_details(
        self,
    ) -> None:
        rows = [(ContactRequest(request_id=5), "Room", "Address", "Tenant", 9)]
        self.requests.list_for_landlord_with_details.return_value = rows

        result = self.service.list_for_landlord_with_details(8)

        self.assertEqual(result, rows)
        self.requests.list_for_landlord_with_details.assert_called_once_with(8)

    def test_landlord_can_approve_request_for_another_tenant(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        result = self.service.update_status(8, 5, "approved")

        self.assertEqual(result.status, "approved")
        self.db.commit.assert_called_once()

    def test_landlord_can_reject_request_for_another_tenant(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        result = self.service.update_status(8, 5, "rejected")

        self.assertEqual(result.status, "rejected")

    def test_tenant_can_cancel_own_pending_request(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        result = self.service.update_status(6, 5, "cancelled")

        self.assertEqual(result.status, "cancelled")

    def test_unrelated_landlord_cannot_update_request(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        with self.assertRaises(ContactRequestForbiddenError):
            self.service.update_status(9, 5, "approved")

        self.db.commit.assert_not_called()

    def test_requesting_tenant_cannot_approve_own_request(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            6,
        )

        with self.assertRaises(ContactRequestForbiddenError):
            self.service.update_status(6, 5, "approved")

        self.db.commit.assert_not_called()

    def test_another_tenant_cannot_cancel_request(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        with self.assertRaises(ContactRequestForbiddenError):
            self.service.update_status(9, 5, "cancelled")

        self.db.commit.assert_not_called()

    def test_only_pending_requests_can_be_updated(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="approved",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )

        with self.assertRaises(ContactRequestStateError):
            self.service.update_status(8, 5, "rejected")

        self.db.commit.assert_not_called()

    def test_missing_request_is_reported(self) -> None:
        self.requests.get_with_listing_landlord.return_value = None

        with self.assertRaises(ContactRequestNotFoundError):
            self.service.update_status(8, 5, "approved")

    def test_database_failure_while_updating_rolls_back(self) -> None:
        contact_request = ContactRequest(
            request_id=5,
            listing_id=14,
            tenant_id=6,
            status="pending",
        )
        self.requests.get_with_listing_landlord.return_value = (
            contact_request,
            8,
        )
        self.db.commit.side_effect = SQLAlchemyError("database failure")

        with self.assertRaises(SQLAlchemyError):
            self.service.update_status(8, 5, "approved")

        self.db.rollback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
