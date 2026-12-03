import json
import logging
import sys
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, text

from app.core.observability import (
    SafeJsonFormatter,
    correlation_scope,
    instrument_database_engine,
)
from app.core.request_context import (
    get_correlation_id,
    reset_correlation_id,
    set_correlation_id,
)


class ObservabilityTests(unittest.TestCase):
    def test_json_formatter_omits_messages_and_unapproved_fields(self) -> None:
        try:
            raise ValueError("private token value")
        except ValueError:
            record = logging.LogRecord(
                name="app.test",
                level=logging.ERROR,
                pathname=__file__,
                lineno=1,
                msg="private notification content",
                args=(),
                exc_info=sys.exc_info(),
            )
        record.event_name = "test_failure"
        record.request_id = "trace-123"
        record.password = "sensitive"
        record.body = "private message"

        token = set_correlation_id("correlation-456")
        try:
            output = SafeJsonFormatter().format(record)
        finally:
            reset_correlation_id(token)
        payload = json.loads(output)

        self.assertEqual(payload["event"], "test_failure")
        self.assertEqual(payload["request_id"], "trace-123")
        self.assertEqual(payload["correlation_id"], "correlation-456")
        self.assertEqual(payload["exception_type"], "ValueError")
        self.assertNotIn("private", output)
        self.assertNotIn("sensitive", output)
        self.assertNotIn("body", payload)

    def test_nested_background_work_keeps_its_correlation_id(self) -> None:
        with correlation_scope("batch-123") as outer_id:
            with correlation_scope() as inner_id:
                self.assertEqual(inner_id, outer_id)
            self.assertEqual(get_correlation_id(), outer_id)

    def test_slow_query_logs_only_a_fingerprint_and_duration(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        instrument_database_engine(engine)
        try:
            with patch(
                "app.core.observability.SLOW_QUERY_THRESHOLD_MS",
                0,
            ):
                with self.assertLogs("app.database", level="WARNING") as logs:
                    with engine.connect() as connection:
                        connection.execute(
                            text("SELECT 'private@example.test'"),
                        ).scalar_one()

            record = logs.records[0]
            self.assertEqual(record.event_name, "database_slow_query")
            self.assertEqual(record.database_operation, "select")
            self.assertEqual(len(record.query_fingerprint), 16)
            self.assertGreaterEqual(record.duration_ms, 0)
            self.assertNotIn("private@example.test", record.getMessage())
            self.assertNotIn("private@example.test", logs.output[0])
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
