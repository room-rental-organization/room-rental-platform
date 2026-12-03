import argparse
import logging
import signal
import threading
import time

from app.core.observability import configure_logging, correlation_scope
from app.services.notification_worker import NotificationWorker


logger = logging.getLogger(__name__)


def main(*, once: bool = False) -> None:
    worker = NotificationWorker()
    if once:
        with correlation_scope():
            started_at = time.perf_counter()
            did_work = worker.run_once()
            logger.info(
                "Notification processing pass completed",
                extra={
                    "event_name": "notification_job_completed",
                    "job_name": "process_notifications",
                    "outcome": "success",
                    "duration_ms": round(
                        (time.perf_counter() - started_at) * 1000,
                        2,
                    ),
                    "did_work": did_work,
                },
            )
        return

    stop_event = threading.Event()
    signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_event.set())
    worker.run(stop_event)


if __name__ == "__main__":
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one batch and exit.",
    )
    main(once=parser.parse_args().once)
