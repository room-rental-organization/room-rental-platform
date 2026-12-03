import logging
import time

from app.core.observability import configure_logging, correlation_scope
from app.db.session import get_session_factory
from app.services.trust_verification_service import TrustVerificationService


logger = logging.getLogger(__name__)


def main() -> None:
    with correlation_scope():
        started_at = time.perf_counter()
        try:
            with get_session_factory()() as db:
                expired_count = (
                    TrustVerificationService(db).expire_due_verifications()
                )
        except Exception as exc:
            logger.error(
                "Verification maintenance failed",
                extra={
                    "event_name": "maintenance_job_failed",
                    "job_name": "expire_verifications",
                    "outcome": "failed",
                    "failure_type": type(exc).__name__,
                    "duration_ms": round(
                        (time.perf_counter() - started_at) * 1000,
                        2,
                    ),
                },
            )
            raise
        logger.info(
            "Verification maintenance completed",
            extra={
                "event_name": "maintenance_job_completed",
                "job_name": "expire_verifications",
                "outcome": "success",
                "duration_ms": round(
                    (time.perf_counter() - started_at) * 1000,
                    2,
                ),
                "expired_requests": expired_count,
            },
        )


if __name__ == "__main__":
    configure_logging()
    main()
