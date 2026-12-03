from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.rental_interest_notification import RentalInterestNotification


class RentalInterestNotificationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_for_user(
        self,
        user_id: int,
        *,
        limit: int = 100,
        offset: int = 0,
        event_types: tuple[str, ...] | None = None,
    ) -> list[RentalInterestNotification]:
        filters = [
            RentalInterestNotification.recipient_user_id == user_id,
            RentalInterestNotification.in_app_visible.is_(True),
            RentalInterestNotification.scheduled_at
            <= self._now(),
        ]
        if event_types is not None:
            filters.append(RentalInterestNotification.event_type.in_(event_types))
        statement = (
            select(RentalInterestNotification)
            .options(
                selectinload(
                    RentalInterestNotification.digest_items,
                ),
            )
            .where(*filters)
            .order_by(
                RentalInterestNotification.created_at.desc(),
                RentalInterestNotification.notification_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(self._db.scalars(statement).all())

    def count_for_user(
        self,
        user_id: int,
        *,
        unread_only: bool = False,
    ) -> int:
        filters = [
            RentalInterestNotification.recipient_user_id == user_id,
            RentalInterestNotification.in_app_visible.is_(True),
            RentalInterestNotification.scheduled_at
            <= self._now(),
        ]
        if unread_only:
            filters.append(RentalInterestNotification.read_at.is_(None))
        return int(
            self._db.scalar(
                select(func.count(RentalInterestNotification.notification_id))
                .where(*filters),
            )
            or 0,
        )

    def mark_all_read(self, user_id: int, read_at: datetime) -> int:
        result = self._db.execute(
            update(RentalInterestNotification)
            .where(
                RentalInterestNotification.recipient_user_id == user_id,
                RentalInterestNotification.in_app_visible.is_(True),
                RentalInterestNotification.read_at.is_(None),
                RentalInterestNotification.scheduled_at <= self._now(),
            )
            .values(read_at=read_at),
        )
        return int(result.rowcount or 0)

    def get_for_user(
        self,
        user_id: int,
        notification_id: int,
        *,
        for_update: bool = False,
    ) -> RentalInterestNotification | None:
        statement = select(RentalInterestNotification).where(
            RentalInterestNotification.notification_id == notification_id,
            RentalInterestNotification.recipient_user_id == user_id,
            RentalInterestNotification.in_app_visible.is_(True),
            RentalInterestNotification.scheduled_at <= self._now(),
        )
        if for_update:
            statement = statement.with_for_update(
                of=RentalInterestNotification,
            )
        statement = statement.options(
            selectinload(RentalInterestNotification.digest_items),
        )
        return self._db.scalar(statement)

    def get_next_pending_whatsapp(
        self,
        now: datetime,
    ) -> RentalInterestNotification | None:
        candidate_id = (
            select(RentalInterestNotification.notification_id)
            .where(
                RentalInterestNotification.whatsapp_delivery_status
                == "pending",
                RentalInterestNotification.scheduled_at <= now,
                (
                    RentalInterestNotification.whatsapp_next_attempt_at.is_(None)
                    | (
                        RentalInterestNotification.whatsapp_next_attempt_at
                        <= now
                    )
                ),
            )
            .order_by(
                RentalInterestNotification.created_at,
                RentalInterestNotification.notification_id,
            )
            .limit(1)
            .with_for_update(
                of=RentalInterestNotification,
                skip_locked=True,
            )
            .scalar_subquery()
        )
        claim = (
            update(RentalInterestNotification)
            .where(
                RentalInterestNotification.notification_id == candidate_id,
                RentalInterestNotification.whatsapp_delivery_status == "pending",
            )
            .values(
                whatsapp_delivery_status="sending",
                whatsapp_started_at=now,
                whatsapp_next_attempt_at=None,
                status="processing",
                processing_at=now,
            )
            .returning(RentalInterestNotification.notification_id)
        )
        notification_id = self._db.scalar(claim)
        if notification_id is None:
            return None

        return self._db.scalar(
            select(RentalInterestNotification)
            .options(
                selectinload(
                    RentalInterestNotification.delivery_attempts,
                ),
            )
            .where(
                RentalInterestNotification.notification_id == notification_id,
            )
            .execution_options(populate_existing=True),
        )

    def list_for_vacancy_pending_whatsapp(
        self,
        vacancy_id: int,
    ) -> list[RentalInterestNotification]:
        statement = (
            select(RentalInterestNotification)
            .where(
                RentalInterestNotification.vacancy_id == vacancy_id,
                RentalInterestNotification.whatsapp_delivery_status
                == "pending",
            )
            .with_for_update(skip_locked=True)
        )
        return list(self._db.scalars(statement).all())

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def list_stale_sending(
        self,
        stale_before: datetime,
        *,
        limit: int = 100,
    ) -> list[RentalInterestNotification]:
        statement = (
            select(RentalInterestNotification)
            .options(
                selectinload(
                    RentalInterestNotification.delivery_attempts,
                ),
            )
            .where(
                RentalInterestNotification.whatsapp_delivery_status
                == "sending",
                RentalInterestNotification.whatsapp_started_at <= stale_before,
            )
            .with_for_update(
                of=RentalInterestNotification,
                skip_locked=True,
            )
            .order_by(
                RentalInterestNotification.whatsapp_started_at,
                RentalInterestNotification.notification_id,
            )
            .limit(limit)
        )
        return list(self._db.scalars(statement).all())

    def list_due_in_app(
        self,
        now: datetime,
        *,
        limit: int = 100,
    ) -> list[RentalInterestNotification]:
        statement = (
            select(RentalInterestNotification)
            .options(
                selectinload(
                    RentalInterestNotification.delivery_attempts,
                ),
            )
            .where(
                RentalInterestNotification.in_app_visible.is_(True),
                RentalInterestNotification.status == "pending",
                RentalInterestNotification.scheduled_at <= now,
            )
            .order_by(
                RentalInterestNotification.scheduled_at,
                RentalInterestNotification.notification_id,
            )
            .with_for_update(
                of=RentalInterestNotification,
                skip_locked=True,
            )
            .limit(limit)
        )
        return list(self._db.scalars(statement).all())
