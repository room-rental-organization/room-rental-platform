from collections.abc import Sequence
from datetime import date, datetime, timezone

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.orm import Session, defer, selectinload, with_expression

from app.core.config import get_settings
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing, ListingPhoto
from app.models.listing_moderation import ListingModeration
from app.models.vacancy import Occupancy, Vacancy
from app.services.rental_state_token import business_date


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

    @staticmethod
    def public_opening_date(now: datetime):
        return (
            select(Vacancy.availability_date)
            .where(Vacancy.listing_id == Listing.listing_id, Vacancy.status == "open",
                   or_(Vacancy.expires_at.is_(None), Vacancy.expires_at > now))
            .order_by(Vacancy.vacancy_id)
            .limit(1)
            .correlate(Listing)
            .scalar_subquery()
        )

    @staticmethod
    def strict_inventory_visible(opening, now: datetime, *, allow_future_interest: bool = False):
        today = business_date(now)
        occupied = select(Occupancy.listing_id).where(
            Occupancy.listing_id == Listing.listing_id,
            Occupancy.move_in_date <= today,
            or_(Occupancy.move_out_date.is_(None), Occupancy.move_out_date > today),
        ).correlate(Listing).exists()
        opening_is_valid = true() if allow_future_interest else and_(opening <= today, ~occupied)
        active = select(RentableSpace.rentable_space_id).outerjoin(
            Property, and_(Property.property_id == RentableSpace.property_id,
                           Property.landlord_id == RentableSpace.landlord_id),
        ).where(RentableSpace.rentable_space_id == Listing.rentable_space_id,
                RentableSpace.landlord_id == Listing.landlord_id,
                RentableSpace.archived_at.is_(None),
                or_(RentableSpace.property_id.is_(None),
                    and_(Property.property_id.is_not(None), Property.archived_at.is_(None))),
                or_(RentableSpace.publication_policy == "legacy",
                    and_(Property.property_id.is_not(None), opening_is_valid))).correlate(Listing, Vacancy).exists()
        return or_(Listing.rentable_space_id.is_(None), active)

    def strict_publication_allows_opening(self, listing_id: int, opening: date, now: datetime) -> bool:
        return bool(self._db.scalar(select(Listing.listing_id).where(
            Listing.listing_id == listing_id, self.strict_inventory_visible(opening, now),
        )))

    @staticmethod
    def strict_cohort():
        return select(RentableSpace.rentable_space_id).where(
            RentableSpace.rentable_space_id == Listing.rentable_space_id,
            RentableSpace.landlord_id == Listing.landlord_id,
            RentableSpace.publication_policy == "confirmed_opening",
        ).correlate(Listing).exists()

    def public_statement(self, published_decisions: Sequence[str], now: datetime):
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
        opening = self.public_opening_date(now)
        statement = (
            select(Listing)
            .options(
                defer(Listing.rentable_space_id),
                with_expression(Listing.public_opening_date, opening),
                selectinload(Listing.photos),
                selectinload(Listing.amenities),
            )
            .where(
                Listing.status == "active",
                Listing.availability_status == "available",
                latest_decision.in_(published_decisions),
                or_(~has_vacancies, opening.is_not(None)),
            )
        )
        if get_settings().strict_publication_enabled:
            statement = statement.where(self.strict_inventory_visible(opening, now)).options(
                with_expression(Listing.public_strict_cohort, self.strict_cohort()),
            )
        return statement

    def get_strict_public_listing(self, listing_id: int, published_decisions: Sequence[str], now: datetime):
        return self._db.scalar(self.public_statement(published_decisions, now).where(Listing.listing_id == listing_id))

    def list_public_listings(
        self,
        published_decisions: Sequence[str],
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Listing]:
        statement = self.public_statement(published_decisions, datetime.now(timezone.utc)).order_by(
            Listing.created_at.desc(), Listing.listing_id.desc(),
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
