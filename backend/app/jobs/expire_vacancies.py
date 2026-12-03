import logging
import time

from app.core.observability import configure_logging, correlation_scope
from app.db.session import get_session_factory
from app.services.vacancy_service import VacancyService


logger = logging.getLogger(__name__)


def main() -> None:
    with correlation_scope():
        started_at = time.perf_counter()
        try:
            with get_session_factory()() as db:
                expired_count = VacancyService(db).expire_due_vacancies()
        except Exception as exc:
            logger.error(
                "Vacancy maintenance failed",
                extra={
                    "event_name": "maintenance_job_failed",
                    "job_name": "expire_vacancies",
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
            "Vacancy maintenance completed",
            extra={
                "event_name": "maintenance_job_completed",
                "job_name": "expire_vacancies",
                "outcome": "success",
                "duration_ms": round(
                    (time.perf_counter() - started_at) * 1000,
                    2,
                ),
                "expired_vacancy_count": expired_count,
            },
        )


if __name__ == "__main__":
    configure_logging()
    main()
