import logging

from app.db.session import get_session_factory
from app.services.rental_interest_service import RentalInterestService


logger = logging.getLogger(__name__)


def main() -> None:
    with get_session_factory()() as db:
        expired_count = RentalInterestService(db).expire_due_interests()
    logger.info(
        "Rental interest maintenance completed",
        extra={
            "expired_interest_count": expired_count,
        },
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
