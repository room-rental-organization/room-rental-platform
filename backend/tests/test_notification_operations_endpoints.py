from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.v1.endpoints.notification_operations import (
    admin_notifications_read_dependency,
    get_notification_operations_service,
    router,
)
from app.db.session import get_db
from app.schemas.notification_operations import (
    NotificationWorkerHealthResponse,
)


class NotificationOperationsEndpointTests(TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1")
        self.service = Mock()
        self.app.dependency_overrides[
            get_notification_operations_service
        ] = lambda: self.service
        self.app.dependency_overrides[get_db] = lambda: Mock()
        self.app.dependency_overrides[
            admin_notifications_read_dependency
        ] = lambda: None
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    def test_worker_health_requires_recent_running_worker(self) -> None:
        self.service.get_worker_health.return_value = NotificationWorkerHealthResponse(
            status="healthy",
            heartbeat_at=datetime(2026, 12, 1, 10),
        )

        response = self.client.get("/api/v1/health/worker")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")

        self.service.get_worker_health.return_value = NotificationWorkerHealthResponse(
            status="stale",
            heartbeat_at=datetime(2026, 12, 1, 9),
        )
        response = self.client.get("/api/v1/health/worker")
        self.assertEqual(response.status_code, 503)

    def test_admin_metrics_and_failed_records_are_paginated_and_safe(self) -> None:
        self.service.get_metrics.return_value = {
            "due_notifications": 2,
            "processing_notifications": 1,
            "failed_notifications": 1,
            "oldest_due_at": None,
            "workers": [],
        }
        metrics = self.client.get("/api/v1/admin/notifications/metrics")
        self.assertEqual(metrics.status_code, 200)
        self.assertEqual(metrics.json()["due_notifications"], 2)

        self.service.list_failed_notifications.return_value = [
            {
                "notification_id": 9,
                "event_type": "vacancy_match",
                "notification_type": "vacancy_match",
                "status": "failed",
                "whatsapp_delivery_status": "failed",
                "scheduled_at": datetime(2026, 12, 1, 10),
                "created_at": datetime(2026, 12, 1, 9),
                "attempts": 3,
                "last_error": "WhatsApp delivery failed (ProviderError).",
                "delivery_attempts": [],
            },
        ]
        failed = self.client.get(
            "/api/v1/admin/notifications/failed?limit=10&offset=2",
        )
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(
            set(failed.json()[0]),
            {
                "notification_id",
                "event_type",
                "notification_type",
                "status",
                "whatsapp_delivery_status",
                "scheduled_at",
                "created_at",
                "attempts",
                "last_error",
                "delivery_attempts",
            },
        )
        self.service.list_failed_notifications.assert_called_once_with(
            limit=10,
            offset=2,
        )
        invalid_limit = self.client.get(
            "/api/v1/admin/notifications/failed?limit=101",
        )
        self.assertEqual(invalid_limit.status_code, 422)

        self.service.list_notifications.return_value = [
            {
                "notification_id": 12,
                "event_type": "saved_search_match",
                "notification_type": "saved_search",
                "status": "pending",
                "in_app_visible": True,
                "whatsapp_delivery_status": "pending",
                "scheduled_at": datetime(2026, 12, 2, 7),
                "created_at": datetime(2026, 12, 1, 10),
                "sent_at": None,
                "attempts": 0,
                "last_error": None,
                "delivery_attempts": [],
            },
        ]
        pending = self.client.get(
            "/api/v1/admin/notifications?status=pending&limit=5",
        )
        self.assertEqual(pending.status_code, 200)
        pending_record = pending.json()[0]
        self.assertNotIn("recipient_user_id", pending_record)
        self.assertNotIn("title", pending_record)
        self.assertNotIn("body", pending_record)
        self.service.list_notifications.assert_called_once_with(
            status_filter="pending",
            limit=5,
            offset=0,
        )
        invalid_status = self.client.get(
            "/api/v1/admin/notifications?status=unknown",
        )
        self.assertEqual(invalid_status.status_code, 422)

    def test_outbox_events_are_admin_only_paginated_and_safe(self) -> None:
        self.service.list_outbox_events.return_value = [
            {
                "outbox_event_id": 25,
                "event_type": "saved_search_match",
                "status": "failed",
                "available_at": datetime(2026, 12, 1, 10),
                "created_at": datetime(2026, 12, 1, 9),
                "attempts": 2,
                "failure_recorded": True,
            },
        ]

        response = self.client.get(
            "/api/v1/admin/notifications/events?status=failed&limit=5&offset=2",
        )

        self.assertEqual(response.status_code, 200)
        event = response.json()[0]
        self.assertEqual(
            set(event),
            {
                "outbox_event_id",
                "event_type",
                "status",
                "available_at",
                "created_at",
                "attempts",
                "failure_recorded",
            },
        )
        self.assertNotIn("saved_search_id", event)
        self.assertNotIn("last_error", event)
        self.service.list_outbox_events.assert_called_once_with(
            status_filter="failed",
            limit=5,
            offset=2,
        )

        invalid_status = self.client.get(
            "/api/v1/admin/notifications/events?status=unknown",
        )
        invalid_limit = self.client.get(
            "/api/v1/admin/notifications/events?limit=101",
        )
        self.assertEqual(invalid_status.status_code, 422)
        self.assertEqual(invalid_limit.status_code, 422)

    def test_admin_endpoints_reject_non_admin_users(self) -> None:
        def deny_non_admin() -> None:
            raise HTTPException(status_code=403, detail="Forbidden")

        self.app.dependency_overrides[
            admin_notifications_read_dependency
        ] = deny_non_admin

        response = self.client.get("/api/v1/admin/notifications/metrics")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.client.get("/api/v1/admin/notifications").status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                "/api/v1/admin/notifications/events",
            ).status_code,
            403,
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
