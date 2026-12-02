import re
import unittest

from fastapi.testclient import TestClient

from app.core.request_context import get_request_id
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


if __name__ == "__main__":
    unittest.main()
