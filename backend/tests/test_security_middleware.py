import re
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.core.request_context import get_correlation_id, get_request_id
from app.db.session import get_db
from app.main import app


class SecurityMiddlewareTests(unittest.TestCase):
    def test_response_contains_request_id_and_security_headers(self) -> None:
        with TestClient(app) as client:
            response = client.get(
                "/health",
                headers={"X-Request-ID": "trace-123"},
            )

        self.assertEqual(response.headers["X-Request-ID"], "trace-123")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
        self.assertIsNone(get_request_id())
        self.assertIsNone(get_correlation_id())

    def test_invalid_request_id_is_replaced_with_generated_value(self) -> None:
        with TestClient(app) as client:
            response = client.get(
                "/health",
                headers={"X-Request-ID": "invalid id"},
            )

        self.assertRegex(
            response.headers["X-Request-ID"],
            re.compile(r"^[0-9a-f]{32}$"),
        )

    def test_request_log_contains_route_status_duration_and_correlation_id(
        self,
    ) -> None:
        with patch("app.main.logger.info") as log_request:
            with TestClient(app) as client:
                response = client.get(
                    "/health",
                    headers={"X-Request-ID": "request-456"},
                )

        self.assertEqual(response.status_code, 200)
        extra = log_request.call_args.kwargs["extra"]
        self.assertEqual(extra["event_name"], "http_request_completed")
        self.assertEqual(extra["route"], "/health")
        self.assertEqual(extra["status_code"], 200)
        self.assertGreaterEqual(extra["duration_ms"], 0)
        self.assertEqual(extra["request_id"], "request-456")

    def test_readiness_returns_503_when_database_is_unavailable(self) -> None:
        database = Mock()
        database.execute.side_effect = SQLAlchemyError("private database detail")
        app.dependency_overrides[get_db] = lambda: database
        try:
            with TestClient(app) as client:
                response = client.get("/health/ready")
        finally:
            app.dependency_overrides.pop(get_db, None)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Database connection unavailable.",
        )

    def test_readiness_and_liveness_succeed_without_database_for_liveness(
        self,
    ) -> None:
        database = Mock()
        app.dependency_overrides[get_db] = lambda: database
        try:
            with TestClient(app) as client:
                liveness = client.get("/health")
                readiness = client.get("/health/ready")
        finally:
            app.dependency_overrides.pop(get_db, None)

        self.assertEqual(liveness.status_code, 200)
        database.execute.assert_called_once()
        self.assertEqual(readiness.status_code, 200)
        self.assertEqual(readiness.json(), {"status": "ok", "database": "ok"})


if __name__ == "__main__":
    unittest.main()
