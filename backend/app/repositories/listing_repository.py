from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer, selectinload

from app.models.listing import Listing, ListingPhoto
from app.models.listing_moderation import ListingModeration
from app.models.vacancy import Vacancy


class ListingRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_for_landlord(self, landlord_id: int) -> list[Listing]:
        statement = (
            select(Listing)
            .options(defer(Listing.rentable_space_id))
            .where(Listing.landlord_id == landlord_id)
            .order_by(Listing.created_at.desc(), Listing.listing_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def get_owned(
        self,
        listing_id: int,
        landlord_id: int,
    ) -> Listing | None:
        statement = select(Listing).where(
            Listing.listing_id == listing_id,
            Listing.landlord_id == landlord_id,
        )
        return self._db.scalar(statement)

    def add(self, listing: Listing) -> Listing:
        self._db.add(listing)
        self._db.flush()
        return listing

    def add_photo(self, listing: Listing, url: str) -> None:
        listing.photos.append(ListingPhoto(url=url))

    def list_all(self) -> list[Listing]:
        statement = select(Listing).order_by(
            Listing.created_at.desc(),
            Listing.listing_id.desc(),
        )
        return list(self._db.scalars(statement).all())

    def list_public_listings(
        self,
        published_decisions: Sequence[str],
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Listing]:
        latest_decision = (
            select(ListingModeration.decision)
            .where(ListingModeration.listing_id == Listing.listing_id)
            .order_by(
                ListingModeration.decided_at.desc(),
                ListingModeration.moderation_id.desc(),
            )
            .limit(1)
            .correlate(Listing)
            .scalar_subquery()
        )
        has_vacancies = (
            select(Vacancy.vacancy_id)
            .where(Vacancy.listing_id == Listing.listing_id)
            .exists()
        )
        has_open_vacancy = (
            select(Vacancy.vacancy_id)
            .where(
                Vacancy.listing_id == Listing.listing_id,
                Vacancy.status == "open",
            )
            .exists()
        )
        statement = (
            select(Listing)
            .options(
                defer(Listing.rentable_space_id),
                selectinload(Listing.photos),
                selectinload(Listing.amenities),
            )
            .where(
                Listing.status == "active",
                Listing.availability_status == "available",
                latest_decision.in_(published_decisions),
                or_(~has_vacancies, has_open_vacancy),
            )
            .order_by(Listing.created_at.desc(), Listing.listing_id.desc())
        )
        if limit is not None:
            statement = statement.limit(limit)
        if offset:
            statement = statement.offset(offset)
        return list(self._db.scalars(statement).all())

    def get_public_by_id(self, listing_id: int) -> Listing | None:
        # Public responses do not need inventory columns during schema rollout.
        return self._db.get(Listing, listing_id, options=(defer(Listing.rentable_space_id),))

    def get_by_id(self, listing_id: int) -> Listing | None:
        return self._db.get(Listing, listing_id)

    def list_pending_listings(self) -> list[Listing]:
        statement = (
            select(Listing)
            .where(Listing.status == "pending")
            .order_by(Listing.created_at, Listing.listing_id)
        )
        return list(self._db.scalars(statement).all())

    def list_active_listings(self) -> list[Listing]:
        statement = (
            select(Listing)
            .where(Listing.status == "active")
            .order_by(Listing.created_at.desc(), Listing.listing_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def list_removed_listings(self) -> list[Listing]:
        statement = (
            select(Listing)
            .where(Listing.status == "removed")
            .order_by(Listing.updated_at.desc(), Listing.listing_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def list_moderation_history(
        self,
        listing_id: int,
    ) -> list[ListingModeration]:
        statement = (
            select(ListingModeration)
            .where(ListingModeration.listing_id == listing_id)
            .order_by(
                ListingModeration.decided_at.desc(),
                ListingModeration.moderation_id.desc(),
            )
        )
        return list(self._db.scalars(statement).all())

    def get_latest_moderation_record(
        self,
        listing_id: int,
    ) -> ListingModeration | None:
        statement = (
            select(ListingModeration)
            .where(ListingModeration.listing_id == listing_id)
            .order_by(
                ListingModeration.decided_at.desc(),
                ListingModeration.moderation_id.desc(),
            )
            .limit(1)
        )
        return self._db.scalar(statement)

    def add_moderation_decision(
        self,
        listing_id: int,
        admin_id: int,
        decision: str,
        reason: str | None,
    ) -> ListingModeration:
        moderation = ListingModeration(
            listing_id=listing_id,
            admin_id=admin_id,
            decision=decision,
            reason=reason,
        )
        self._db.add(moderation)
        self._db.flush()
        return moderation

    def get_latest_moderation_decisions(
        self,
        listing_ids: Sequence[int],
    ) -> dict[int, str]:
        if not listing_ids:
            return {}

        ranked_decisions = (
            select(
                ListingModeration.listing_id,
                ListingModeration.decision,
                func.row_number()
                .over(
                    partition_by=ListingModeration.listing_id,
                    order_by=(
                        ListingModeration.decided_at.desc(),
                        ListingModeration.moderation_id.desc(),
                    ),
                )
                .label("decision_rank"),
            )
            .where(ListingModeration.listing_id.in_(listing_ids))
            .subquery()
        )
        statement = select(
            ranked_decisions.c.listing_id,
            ranked_decisions.c.decision,
        ).where(ranked_decisions.c.decision_rank == 1)

        return {
            row.listing_id: row.decision
            for row in self._db.execute(statement)
        }
