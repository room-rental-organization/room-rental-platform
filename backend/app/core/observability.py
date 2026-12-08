import hashlib
import json
import logging
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from logging import LogRecord
from typing import Any, Iterator
from uuid import uuid4

from sqlalchemy import Engine, event

from app.core.request_context import (
    get_correlation_id,
    get_request_id,
    reset_correlation_id,
    set_correlation_id,
)


SLOW_QUERY_THRESHOLD_MS = 500.0
_SAFE_FIELDS = (
    "event_name",
    "method",
    "route",
    "status_code",
    "duration_ms",
    "database_operation",
    "query_fingerprint",
    "provider",
    "failure_type",
    "worker_id",
    "job_name",
    "outcome",
    "batch_size",
    "did_work",
    "expired_vacancy_count",
    "expired_requests",
    "expired_interest_count",
    "direction",
    "eligible_candidates",
    "returned_matches",
)
_SQL_LITERAL_PATTERN = re.compile(r"'(?:''|[^'])*'|\b\d+(?:\.\d+)?\b")
_SPACE_PATTERN = re.compile(r"\s+")


class SafeJsonFormatter(logging.Formatter):
    def format(self, record: LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=timezone.utc,
            ).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": getattr(record, "event_name", "application_log"),
        }
        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id is not None:
            payload["request_id"] = request_id
        correlation_id = get_correlation_id()
        if correlation_id is not None:
            payload["correlation_id"] = correlation_id

        for field in _SAFE_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info and record.exc_info[0] is not None:
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


def log_database_failure(logger: logging.Logger, operation: str, error: Exception) -> None:
    logger.error(
        "Database operation failed: %s (%s)",
        operation,
        type(error).__name__,
        extra={"event_name": "database_operation_failed", "database_operation": operation,
               "failure_type": type(error).__name__},
    )


def configure_logging() -> None:
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    if not root_logger.handlers:
        root_logger.addHandler(logging.StreamHandler())
    for handler in root_logger.handlers:
        handler.setFormatter(SafeJsonFormatter())


@contextmanager
def correlation_scope(value: str | None = None) -> Iterator[str]:
    correlation_id = value or get_correlation_id() or uuid4().hex
    token = set_correlation_id(correlation_id)
    try:
        yield correlation_id
    finally:
        reset_correlation_id(token)


def instrument_database_engine(engine: Engine) -> None:
    if not event.contains(engine, "before_cursor_execute", _before_cursor_execute):
        event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    if not event.contains(engine, "after_cursor_execute", _after_cursor_execute):
        event.listen(engine, "after_cursor_execute", _after_cursor_execute)
    if not event.contains(engine, "handle_error", _handle_database_error):
        event.listen(engine, "handle_error", _handle_database_error)


def _before_cursor_execute(
    _connection: Any,
    _cursor: Any,
    _statement: str,
    _parameters: Any,
    context: Any,
    _executemany: bool,
) -> None:
    context._observability_started_at = time.perf_counter()


def _after_cursor_execute(
    _connection: Any,
    _cursor: Any,
    statement: str,
    _parameters: Any,
    context: Any,
    _executemany: bool,
) -> None:
    started_at = getattr(context, "_observability_started_at", None)
    if started_at is None:
        return
    duration_ms = (time.perf_counter() - started_at) * 1000
    if duration_ms < SLOW_QUERY_THRESHOLD_MS:
        return
    logging.getLogger("app.database").warning(
        "Slow database query",
        extra=_query_log_fields(
            statement,
            duration_ms=round(duration_ms, 2),
            event_name="database_slow_query",
        ),
    )


def _handle_database_error(exception_context: Any) -> None:
    context = exception_context.execution_context
    statement = exception_context.statement or ""
    started_at = (
        getattr(context, "_observability_started_at", None)
        if context is not None
        else None
    )
    duration_ms = (
        round((time.perf_counter() - started_at) * 1000, 2)
        if started_at is not None
        else None
    )
    extra = _query_log_fields(
        statement,
        event_name="database_query_failed",
    )
    if duration_ms is not None:
        extra["duration_ms"] = duration_ms
    original_exception = exception_context.original_exception
    extra["failure_type"] = type(original_exception).__name__
    logging.getLogger("app.database").error(
        "Database query failed",
        extra=extra,
    )


def _query_log_fields(
    statement: str,
    *,
    event_name: str,
    duration_ms: float | None = None,
) -> dict[str, Any]:
    normalized_statement = _SPACE_PATTERN.sub(" ", statement).strip().lower()
    normalized_statement = _SQL_LITERAL_PATTERN.sub("?", normalized_statement)
    operation = (
        normalized_statement.split(" ", 1)[0]
        if normalized_statement
        else "unknown"
    )
    fingerprint = hashlib.sha256(
        normalized_statement.encode("utf-8"),
    ).hexdigest()[:16]
    fields: dict[str, Any] = {
        "event_name": event_name,
        "database_operation": operation,
        "query_fingerprint": fingerprint,
    }
    if duration_ms is not None:
        fields["duration_ms"] = duration_ms
    return fields
