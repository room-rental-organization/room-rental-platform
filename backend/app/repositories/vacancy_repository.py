from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.vacancy import Vacancy, VacancyLifecycleEvent


ACTIVE_STATUSES = ("upcoming", "open", "paused")


class VacancyRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, vacancy: Vacancy) -> Vacancy:
        self._db.add(vacancy)
        self._db.flush()
        return vacancy

    def add_event(self, event: VacancyLifecycleEvent) -> None:
        self._db.add(event)

    def list_events(
        self,
        vacancy_id: int,
    ) -> list[tuple[VacancyLifecycleEvent, str | None]]:
        statement = (
            select(VacancyLifecycleEvent, User.full_name)
            .outerjoin(
                User,
                User.user_id == VacancyLifecycleEvent.actor_user_id,
            )
            .where(VacancyLifecycleEvent.vacancy_id == vacancy_id)
            .order_by(
                VacancyLifecycleEvent.occurred_at,
                VacancyLifecycleEvent.event_id,
            )
        )
        return list(self._db.execute(statement).all())

    def get_by_id(
        self,
        vacancy_id: int,
        *,
        for_update: bool = False,
    ) -> Vacancy | None:
        statement = select(Vacancy).where(Vacancy.vacancy_id == vacancy_id)
        if for_update:
            statement = statement.with_for_update()
        return self._db.scalar(statement)

    def get_active_for_listing(self, listing_id: int) -> Vacancy | None:
        statement = (
            select(Vacancy)
            .where(
                Vacancy.listing_id == listing_id,
                Vacancy.status.in_(ACTIVE_STATUSES),
            )
            .order_by(Vacancy.created_at.desc(), Vacancy.vacancy_id.desc())
        )
        return self._db.scalar(statement)

    def get_open_for_listing(self, listing_id: int) -> Vacancy | None:
        statement = (
            select(Vacancy)
            .where(
                Vacancy.listing_id == listing_id,
                Vacancy.status == "open",
            )
            .order_by(Vacancy.created_at.desc(), Vacancy.vacancy_id.desc())
        )
        return self._db.scalar(statement)

    def list_for_landlord(self, landlord_id: int) -> list[Vacancy]:
        from app.models.listing import Listing

        statement = (
            select(Vacancy)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .where(Listing.landlord_id == landlord_id)
            .order_by(Vacancy.created_at.desc(), Vacancy.vacancy_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def list_all(self) -> list[Vacancy]:
        statement = select(Vacancy).order_by(
            Vacancy.created_at.desc(),
            Vacancy.vacancy_id.desc(),
        )
        return list(self._db.scalars(statement).all())

    def list_for_listing(self, listing_id: int) -> list[Vacancy]:
        statement = (
            select(Vacancy)
            .where(Vacancy.listing_id == listing_id)
            .order_by(Vacancy.created_at.desc(), Vacancy.vacancy_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def list_due_for_expiry(self, now: datetime) -> list[int]:
        statement = (
            select(Vacancy.vacancy_id)
            .where(
                Vacancy.status.in_(ACTIVE_STATUSES),
                Vacancy.expires_at.is_not(None),
                Vacancy.expires_at <= now,
            )
            .order_by(Vacancy.expires_at, Vacancy.vacancy_id)
        )
        return list(self._db.scalars(statement).all())

    def count_by_status_for_landlord(
        self,
        landlord_id: int,
    ) -> dict[str, int]:
        from app.models.listing import Listing

        statement = (
            select(Vacancy.status, func.count(Vacancy.vacancy_id))
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .where(Listing.landlord_id == landlord_id)
            .group_by(Vacancy.status)
        )
        return {status: int(count) for status, count in self._db.execute(statement)}
