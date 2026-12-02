import logging

from app.db.session import get_session_factory
from app.services.trust_verification_service import TrustVerificationService


logger = logging.getLogger(__name__)


def main() -> None:
    with get_session_factory()() as db:
        expired_count = TrustVerificationService(db).expire_due_verifications()
    logger.info(
        "Verification maintenance completed",
        extra={"expired_requests": expired_count},
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
