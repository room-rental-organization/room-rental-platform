import logging

from app.db.session import get_session_factory
from app.services.vacancy_service import VacancyService


logger = logging.getLogger(__name__)


def main() -> None:
    with get_session_factory()() as db:
        expired_count = VacancyService(db).expire_due_vacancies()
    logger.info(
        "Vacancy maintenance completed",
        extra={"expired_vacancy_count": expired_count},
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
