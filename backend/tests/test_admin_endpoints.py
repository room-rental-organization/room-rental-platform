import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.admin import (
    accounts_read_dependency,
    accounts_restrict_dependency,
    accounts_roles_dependency,
    get_account_moderation_service,
    listings_review_dependency,
    get_listing_moderation_service,
    get_security_audit_query_service,
    get_marketplace_analytics_service,
    get_matching_notification_analytics_service,
    get_tenant_journey_analytics_service,
    operations_read_dependency,
    permissions_manage_dependency,
    router,
)
from app.db.session import get_db
from app.models.role import Role
from app.models.user import User
from app.schemas.account_moderation import AccountModerationResponse
from app.repositories.role_repository import RoleRepository
from app.schemas.listing import ListingResponse
from app.schemas.listing_moderation import ListingModerationResponse
from app.schemas.marketplace_analytics import MarketplaceAnalyticsResponse
from app.schemas.matching_notification_analytics import (
    AnalyticsConversion,
    MatchingNotificationAnalyticsResponse,
)
from app.schemas.tenant_journey_analytics import (
    TenantJourneyAnalyticsResponse,
)
from app.services.role_service import RoleService, UserNotFoundError
from app.services.listing_moderation_service import (
    ModerationListingNotFoundError,
    ModerationStateError,
)


class AdminRoleEndpointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1")
        self.monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        self.monitor_patch.start()
        self.addCleanup(self.monitor_patch.stop)
        self.db = Mock()
        self.db.scalar.return_value = 1
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.admin = User(user_id=4)
        self.app.dependency_overrides[get_current_user] = lambda: self.admin
        for dependency in (
            accounts_read_dependency,
            accounts_restrict_dependency,
            accounts_roles_dependency,
            listings_review_dependency,
            operations_read_dependency,
            permissions_manage_dependency,
        ):
            self.app.dependency_overrides[dependency] = lambda: self.admin
        self.moderation_service = Mock()
        self.app.dependency_overrides[get_listing_moderation_service] = (
            lambda: self.moderation_service
        )
        self.account_moderation_service = Mock()
        self.app.dependency_overrides[get_account_moderation_service] = (
            lambda: self.account_moderation_service
        )
        self.audit_query_service = Mock()
        self.app.dependency_overrides[get_security_audit_query_service] = (
            lambda: self.audit_query_service
        )
        self.analytics_service = Mock()
        self.app.dependency_overrides[get_marketplace_analytics_service] = (
            lambda: self.analytics_service
        )
        self.matching_notification_service = Mock()
        self.app.dependency_overrides[
            get_matching_notification_analytics_service
        ] = lambda: self.matching_notification_service
        self.tenant_journey_service = Mock()
        self.app.dependency_overrides[
            get_tenant_journey_analytics_service
        ] = lambda: self.tenant_journey_service
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    @staticmethod
    def make_listing(status: str = "pending") -> ListingResponse:
        return ListingResponse(
            listing_id=12,
            area_id=3,
            title="A room",
            description="A room description",
            room_type="single_room",
            monthly_rent=Decimal("4200.00"),
            deposit_amount=Decimal("4200.00"),
            address="Test address",
            date_available=date(2026, 11, 1),
            status=status,
            created_at=datetime(2026, 10, 1),
            photos=[],
        )

    @staticmethod
    def make_moderation() -> ListingModerationResponse:
        return ListingModerationResponse(
            moderation_id=2,
            listing_id=12,
            admin_id=4,
            decision="rejected",
            reason="Missing details",
            decided_at=datetime(2026, 10, 2),
        )

    def test_admin_can_list_pending_listings(self) -> None:
        self.moderation_service.list_pending_listings.return_value = [
            self.make_listing(),
        ]

        response = self.client.get("/api/v1/admin/listings/pending")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["listing_id"], 12)

    def test_admin_can_list_published_listings(self) -> None:
        self.moderation_service.list_published_listings.return_value = [
            self.make_listing(status="active"),
        ]

        response = self.client.get("/api/v1/admin/listings/published")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["status"], "active")

    def test_admin_can_list_removed_listings(self) -> None:
        self.moderation_service.list_removed_listings.return_value = [
            self.make_listing(status="removed"),
        ]

        response = self.client.get("/api/v1/admin/listings/removed")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["status"], "removed")

    @staticmethod
    def make_marketplace_analytics() -> MarketplaceAnalyticsResponse:
        return MarketplaceAnalyticsResponse(
            reporting_period={
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 1, 31),
                "start_at": datetime(2026, 1, 1),
                "end_at_exclusive": datetime(2026, 2, 1),
                "grain": "weekly",
            },
            inventory={
                "as_of": datetime(2026, 2, 1),
                "registered_tenants": 2,
                "registered_landlords": 1,
                "total_rooms": 3,
                "total_properties": None,
                "property_count_available": False,
                "property_count_note": "No property key.",
                "active_vacancies": 1,
                "upcoming_vacancies": 0,
                "filled_vacancies": 1,
                "cancelled_vacancies": 0,
                "expired_vacancies": 0,
                "total_enquiries": 2,
                "active_enquiries": 1,
            },
            metrics={
                "vacancies_opened": 1,
                "vacancies_filled": 1,
                "vacancy_fill_rate_numerator": 1,
                "vacancy_fill_rate_denominator": 1,
                "enquiries": 1,
                "completed_viewings": 0,
                "average_time_to_fill_days": 2.0,
                "average_landlord_response_hours": 1.0,
                "vacancy_fill_rate": 1.0,
                "vacancy_enquiry_conversion_rate": 0.0,
                "tenant_to_vacancy_match_conversion_rate": None,
            },
            data_quality={
                "fills_without_prior_open_event": 0,
                "filled_events_without_occupancy": 0,
                "enquiries_without_lead_history": 0,
                "enquiries_without_landlord_response_record": 0,
            },
            buckets=[],
            metric_definitions={},
        )

    def test_marketplace_analytics_uses_operations_permission_and_filters(self):
        self.analytics_service.report.return_value = (
            self.make_marketplace_analytics()
        )

        response = self.client.get(
            "/api/v1/admin/analytics/marketplace",
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "grain": "weekly",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["inventory"]["total_properties"], None)
        self.analytics_service.report.assert_called_once_with(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "weekly",
        )

    def test_marketplace_analytics_requires_operations_permission(self):
        self.app.dependency_overrides.pop(operations_read_dependency)
        self.db.scalar.return_value = None

        with patch.object(
            RoleRepository,
            "list_for_user",
            return_value=[Role(role_id=1, name="admin")],
        ):
            response = self.client.get(
                "/api/v1/admin/analytics/marketplace",
                params={
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-31",
                },
            )

        self.assertEqual(response.status_code, 403)
        self.analytics_service.report.assert_not_called()

    @staticmethod
    def make_tenant_journey_analytics() -> TenantJourneyAnalyticsResponse:
        from app.schemas.tenant_journey_analytics import (
            TenantJourneyConversion,
        )

        available_conversion = TenantJourneyConversion(
            numerator=1,
            denominator=2,
            rate=0.5,
            available=True,
            measurement="event_cohort",
            definition="Recorded event cohort.",
        )
        unavailable_conversion = TenantJourneyConversion(
            numerator=None,
            denominator=None,
            rate=None,
            available=False,
            measurement="unavailable",
            definition="No recorded event.",
            limitation="Tracking is unavailable.",
        )
        return TenantJourneyAnalyticsResponse(
            reporting_period={
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 1, 31),
                "start_at": datetime(2026, 1, 1),
                "end_at_exclusive": datetime(2026, 2, 1),
                "grain": "weekly",
                "as_of": datetime(2026, 2, 1),
            },
            counts={
                "tenant_registrations": 0,
                "rental_profiles_created": 0,
                "currently_complete_profiles": 0,
                "ready_to_move_activations": 0,
                "discovered_vacancies": 0,
                "vacancy_detail_views": None,
                "saved_listing_records": 0,
                "saved_vacancy_events": None,
                "enquiries": 0,
                "viewings_arranged": 0,
                "successful_rental_outcomes": 0,
            },
            metrics={
                "profile_completion": available_conversion,
                "ready_to_move_activation": available_conversion,
                "vacancy_detail_to_enquiry": unavailable_conversion,
                "saved_vacancy_to_enquiry": unavailable_conversion,
                "enquiry_to_viewing": available_conversion,
                "viewing_to_successful_outcome": available_conversion,
                "tenant_time_to_find_accommodation_days": None,
                "tenant_time_to_find_available": False,
                "tenant_time_to_find_limitation": "No search start event.",
            },
            event_coverage=[],
            data_quality={
                "enquiries_without_lead_stage_history": 0,
                "viewing_events_without_vacancy_link": 0,
                "saved_listing_history_is_complete": False,
                "profile_completion_event_available": False,
                "ready_to_move_activation_history_is_complete": False,
            },
        )

    def test_tenant_journey_analytics_uses_operations_permission_and_filters(
        self,
    ) -> None:
        self.tenant_journey_service.report.return_value = (
            self.make_tenant_journey_analytics()
        )

        response = self.client.get(
            "/api/v1/admin/analytics/tenant-journey",
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "grain": "weekly",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["metrics"]["saved_vacancy_to_enquiry"]["available"])
        self.tenant_journey_service.report.assert_called_once_with(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "weekly",
        )

    def test_tenant_journey_analytics_requires_operations_permission(self) -> None:
        self.app.dependency_overrides.pop(operations_read_dependency)
        self.db.scalar.return_value = None

        with patch.object(
            RoleRepository,
            "list_for_user",
            return_value=[Role(role_id=1, name="admin")],
        ):
            response = self.client.get(
                "/api/v1/admin/analytics/tenant-journey",
                params={
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-31",
                },
            )

        self.assertEqual(response.status_code, 403)
        self.tenant_journey_service.report.assert_not_called()

    @staticmethod
    def make_matching_notification_analytics() -> MatchingNotificationAnalyticsResponse:
        conversion = AnalyticsConversion(
            numerator=0,
            denominator=0,
            rate=None,
            available=True,
            definition="Cohort conversion.",
        )
        return MatchingNotificationAnalyticsResponse(
            reporting_period={
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 1, 31),
                "start_at": datetime(2026, 1, 1),
                "end_at_exclusive": datetime(2026, 2, 1),
                "grain": "weekly",
                "as_of": datetime(2026, 2, 1),
            },
            matching={
                "total_matches_generated": 0,
                "matches_by_score_range": [],
                "average_compatibility_score": None,
                "eligible_tenant_candidates": 0,
                "eligible_vacancy_candidates": 0,
                "matching_executions": 0,
                "average_execution_time_ms": None,
                "currently_stale_matches": 0,
                "match_to_enquiry": conversion,
                "match_to_viewing": conversion,
                "match_to_successful_rental": conversion,
                "historical_run_metrics_available": False,
                "historical_run_metrics_limitation": "No historical runs.",
            },
            notifications={
                "notifications_generated": 0,
                "notifications_processed": 0,
                "retry_rate": None,
                "provider_confirmed_whatsapp_deliveries": 0,
                "provider_confirmed_whatsapp_delivery_rate": None,
                "notification_to_vacancy_view": conversion,
                "notification_to_enquiry": conversion,
                "duplicate_prevention_enforced": True,
                "duplicate_prevention_mechanism": "Unique event keys.",
                "duplicate_suppressions_observed": None,
                "duplicate_suppression_count_available": False,
                "channels": [],
            },
            event_coverage=[],
        )

    def test_matching_notification_analytics_uses_operations_permission_and_filters(
        self,
    ) -> None:
        self.matching_notification_service.report.return_value = (
            self.make_matching_notification_analytics()
        )

        response = self.client.get(
            "/api/v1/admin/analytics/matching-notifications",
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-01-31",
                "grain": "weekly",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["matching"]["total_matches_generated"], 0)
        self.matching_notification_service.report.assert_called_once_with(
            date(2026, 1, 1),
            date(2026, 1, 31),
            "weekly",
        )

    def test_matching_notification_analytics_requires_operations_permission(
        self,
    ) -> None:
        self.app.dependency_overrides.pop(operations_read_dependency)
        self.db.scalar.return_value = None

        with patch.object(
            RoleRepository,
            "list_for_user",
            return_value=[Role(role_id=1, name="admin")],
        ):
            response = self.client.get(
                "/api/v1/admin/analytics/matching-notifications",
                params={
                    "start_date": "2026-01-01",
                    "end_date": "2026-01-31",
                },
            )

        self.assertEqual(response.status_code, 403)
        self.matching_notification_service.report.assert_not_called()

    def test_audit_log_requires_grant_and_passes_filters(self) -> None:
        self.audit_query_service.list_events.return_value = []
        with patch.object(
            RoleRepository,
            "list_for_user",
            return_value=[Role(role_id=1, name="admin")],
        ):
            response = self.client.get(
                "/api/v1/admin/audit-events",
                params={
                    "actor_user_id": 12,
                    "action_type": "account.restricted",
                    "resource_type": "user",
                    "resource_id": "42",
                    "limit": 25,
                    "offset": 5,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.audit_query_service.list_events.assert_called_once_with(
            actor_user_id=12,
            action_type="account.restricted",
            resource_type="user",
            resource_id="42",
            limit=25,
            offset=5,
        )

        self.db.scalar.return_value = None
        self.audit_query_service.list_events.reset_mock()
        with patch.object(
            RoleRepository,
            "list_for_user",
            return_value=[Role(role_id=1, name="admin")],
        ):
            denied_response = self.client.get(
                "/api/v1/admin/audit-events",
            )

        self.assertEqual(denied_response.status_code, 403)
        self.audit_query_service.list_events.assert_not_called()

    def test_admin_can_read_listing_moderation_history(self) -> None:
        self.moderation_service.get_moderation_history.return_value = [
            self.make_moderation(),
        ]

        response = self.client.get(
            "/api/v1/admin/listings/12/moderation-history",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["decision"], "rejected")

    def test_approval_uses_authenticated_admin_id(self) -> None:
        self.moderation_service.approve_listing.return_value = self.make_listing(
            status="active",
        )

        response = self.client.post(
            "/api/v1/admin/listings/12/approve",
            json={"reason": "Meets requirements"},
        )

        self.assertEqual(response.status_code, 200)
        self.moderation_service.approve_listing.assert_called_once_with(
            12,
            4,
            "Meets requirements",
        )

    def test_rejection_uses_authenticated_admin_id_and_reason(self) -> None:
        self.moderation_service.reject_listing.return_value = self.make_listing(
            status="draft",
        )

        response = self.client.post(
            "/api/v1/admin/listings/12/reject",
            json={"reason": "Missing details"},
        )

        self.assertEqual(response.status_code, 200)
        self.moderation_service.reject_listing.assert_called_once_with(
            12,
            4,
            "Missing details",
        )

    def test_rejection_requires_a_nonblank_reason(self) -> None:
        response = self.client.post(
            "/api/v1/admin/listings/12/reject",
            json={"reason": "   "},
        )

        self.assertEqual(response.status_code, 422)
        self.moderation_service.reject_listing.assert_not_called()

    def test_hide_uses_authenticated_admin_id_and_reason(self) -> None:
        self.moderation_service.hide_listing.return_value = self.make_listing(
            status="removed",
        )

        response = self.client.post(
            "/api/v1/admin/listings/12/hide",
            json={"reason": "Policy violation"},
        )

        self.assertEqual(response.status_code, 200)
        self.moderation_service.hide_listing.assert_called_once_with(
            12,
            4,
            "Policy violation",
        )

    def test_admin_can_request_listing_corrections(self) -> None:
        self.moderation_service.request_corrections.return_value = (
            self.make_listing(status="draft")
        )

        response = self.client.post(
            "/api/v1/admin/listings/12/request-corrections",
            json={"reason": "Correct the listing description."},
        )

        self.assertEqual(response.status_code, 200)
        self.moderation_service.request_corrections.assert_called_once_with(
            12,
            4,
            "Correct the listing description.",
        )

    def test_admin_can_restore_listing_with_a_reason(self) -> None:
        self.moderation_service.restore_listing.return_value = self.make_listing(
            status="active",
        )

        response = self.client.post(
            "/api/v1/admin/listings/12/restore",
            json={"reason": "The investigation has been completed."},
        )

        self.assertEqual(response.status_code, 200)
        self.moderation_service.restore_listing.assert_called_once_with(
            12,
            4,
            "The investigation has been completed.",
        )

    def test_account_restriction_uses_authenticated_admin_and_reason(self) -> None:
        self.account_moderation_service.restrict.return_value = (
            AccountModerationResponse(
                user_id=23,
                is_suspended=True,
                action="restricted",
                reason="Repeated fraud reports.",
                actor_user_id=4,
                created_at=datetime(2026, 12, 2),
            )
        )

        response = self.client.post(
            "/api/v1/admin/users/23/restrict",
            json={"reason": "Repeated fraud reports."},
        )

        self.assertEqual(response.status_code, 200)
        self.account_moderation_service.restrict.assert_called_once_with(
            23,
            4,
            "Repeated fraud reports.",
        )

    def test_moderation_state_conflict_maps_to_409(self) -> None:
        self.moderation_service.approve_listing.side_effect = (
            ModerationStateError("Only pending listings can be moderated.")
        )

        response = self.client.post("/api/v1/admin/listings/12/approve")

        self.assertEqual(response.status_code, 409)

    def test_missing_listing_history_maps_to_404(self) -> None:
        self.moderation_service.get_moderation_history.side_effect = (
            ModerationListingNotFoundError("Listing does not exist.")
        )

        response = self.client.get(
            "/api/v1/admin/listings/999/moderation-history",
        )

        self.assertEqual(response.status_code, 404)

    def test_database_error_maps_to_503(self) -> None:
        self.moderation_service.list_pending_listings.side_effect = (
            SQLAlchemyError("database unavailable")
        )

        response = self.client.get("/api/v1/admin/listings/pending")

        self.assertEqual(response.status_code, 503)

    def test_non_admin_cannot_access_moderation_queue(self) -> None:
        self.app.dependency_overrides.pop(listings_review_dependency)
        self.app.dependency_overrides[get_current_user] = lambda: User(
            user_id=5,
        )
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=2, name="tenant"),
        ]

        with patch(
            "app.api.dependencies.RoleRepository",
            return_value=role_repository,
        ):
            response = self.client.get("/api/v1/admin/listings/pending")

        self.assertEqual(response.status_code, 403)
        self.moderation_service.list_pending_listings.assert_not_called()

    def test_admin_can_grant_landlord_role_to_another_user(self) -> None:
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="admin"),
        ]
        role_service = Mock()
        role_service.grant_landlord_role.return_value = True

        with (
            patch(
                "app.api.dependencies.RoleRepository",
                return_value=role_repository,
            ),
            patch("app.api.v1.endpoints.admin.RoleService", return_value=role_service),
        ):
            response = self.client.post(
                "/api/v1/admin/users/23/roles/landlord",
                json={"reason": "Verified landlord credentials."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"user_id": 23, "role": "landlord", "granted": True},
        )
        role_service.grant_landlord_role.assert_called_once_with(
            target_user_id=23,
            granted_by_user_id=4,
            reason="Verified landlord credentials.",
        )

    def test_repeat_grant_reports_no_change(self) -> None:
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="admin"),
        ]
        role_service = Mock()
        role_service.grant_landlord_role.return_value = False

        with (
            patch(
                "app.api.dependencies.RoleRepository",
                return_value=role_repository,
            ),
            patch("app.api.v1.endpoints.admin.RoleService", return_value=role_service),
        ):
            response = self.client.post(
                "/api/v1/admin/users/23/roles/landlord",
                json={"reason": "Verified landlord credentials."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["granted"])

    def test_non_admin_cannot_grant_landlord_role(self) -> None:
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=2, name="tenant"),
        ]
        self.app.dependency_overrides.pop(accounts_roles_dependency)

        with (
            patch(
                "app.api.dependencies.RoleRepository",
                return_value=role_repository,
            ),
            patch("app.api.v1.endpoints.admin.RoleService") as role_service,
        ):
            response = self.client.post(
                "/api/v1/admin/users/23/roles/landlord",
                json={"reason": "Verified landlord credentials."},
            )

        self.assertEqual(response.status_code, 403)
        role_service.assert_not_called()

    def test_admin_cannot_grant_landlord_role_to_themselves(self) -> None:
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="admin"),
        ]

        with (
            patch(
                "app.api.dependencies.RoleRepository",
                return_value=role_repository,
            ),
            patch("app.api.v1.endpoints.admin.RoleService") as role_service,
        ):
            response = self.client.post(
                "/api/v1/admin/users/4/roles/landlord",
                json={"reason": "Verified landlord credentials."},
            )

        self.assertEqual(response.status_code, 403)
        role_service.assert_not_called()

    def test_unknown_target_user_returns_not_found(self) -> None:
        role_repository = Mock()
        role_repository.list_for_user.return_value = [
            Role(role_id=1, name="admin"),
        ]
        role_service = Mock()
        role_service.grant_landlord_role.side_effect = UserNotFoundError(
            "User does not exist.",
        )

        with (
            patch(
                "app.api.dependencies.RoleRepository",
                return_value=role_repository,
            ),
            patch("app.api.v1.endpoints.admin.RoleService", return_value=role_service),
        ):
            response = self.client.post(
                "/api/v1/admin/users/999/roles/landlord",
                json={"reason": "Verified landlord credentials."},
            )

        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
