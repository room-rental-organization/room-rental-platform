import argparse
import logging
import signal
import threading

from app.services.notification_worker import NotificationWorker


logger = logging.getLogger(__name__)


def main(*, once: bool = False) -> None:
    worker = NotificationWorker()
    if once:
        did_work = worker.run_once()
        logger.info(
            "Notification processing pass completed",
            extra={"did_work": did_work},
        )
        return

    stop_event = threading.Event()
    signal.signal(signal.SIGINT, lambda _signum, _frame: stop_event.set())
    signal.signal(signal.SIGTERM, lambda _signum, _frame: stop_event.set())
    worker.run(stop_event)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process one batch and exit.",
    )
    main(once=parser.parse_args().once)
