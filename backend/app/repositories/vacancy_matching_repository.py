from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Date,
    Integer,
    case,
    cast,
    exists,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import get_settings
from app.repositories.listing_repository import ListingRepository
from app.services.rental_state_token import BUSINESS_ZONE, business_date
from app.core.vacancy_matching_rules import (
    ACCOMMODATION_TYPE_POINTS,
    BUDGET_POINTS,
    LOCATION_POINTS,
    MOVE_IN_DATE_POINTS,
    MOVE_IN_WINDOW_DAYS,
)
from app.models.amenity import listing_amenities
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.role import Role
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_amenities,
    tenant_rental_profile_locations,
)
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Vacancy, VacancyLifecycleEvent


class VacancyMatchingRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def count_eligible_profiles(
        self,
        vacancy: Vacancy,
        listing: Listing,
        *,
        consent_version: str,
        today: date,
        minimum_score: Decimal | None = None,
    ) -> int:
        filters = self._eligibility_filters(
            vacancy,
            listing,
            consent_version=consent_version,
            today=today,
        )
        if minimum_score is not None:
            filters += (
                self._score_expression(vacancy, listing) >= minimum_score,
            )
        statement = select(func.count(TenantRentalProfile.profile_id)).where(
            *filters,
        )
        return int(self._db.scalar(statement) or 0)

    def list_eligible_profiles(
        self,
        vacancy: Vacancy,
        listing: Listing,
        *,
        consent_version: str,
        today: date,
        limit: int,
        offset: int,
        minimum_score: Decimal | None = None,
        tenant_id: int | None = None,
        scored: bool = False,
    ) -> list:
        filters = list(
            self._eligibility_filters(
                vacancy,
                listing,
                consent_version=consent_version,
                today=today,
            ),
        )
        if tenant_id is not None:
            filters.append(TenantRentalProfile.tenant_id == tenant_id)
        if minimum_score is not None:
            filters.append(
                self._score_expression(vacancy, listing) >= minimum_score,
            )
        statement = (
            select(TenantRentalProfile)
            .options(
                selectinload(TenantRentalProfile.preferred_locations),
                selectinload(TenantRentalProfile.required_amenities),
            )
            .where(
                *filters,
            )
            .order_by(
                self._score_expression(vacancy, listing).desc(),
                TenantRentalProfile.expected_move_in_date,
                TenantRentalProfile.profile_id,
            )
            .limit(limit)
            .offset(offset)
        )
        if scored:
            return list(self._db.execute(statement.add_columns(*self._score_parts(vacancy, listing))))
        return list(self._db.scalars(statement).all())

    def count_eligible_vacancies(
        self,
        profile_id: int,
        *,
        consent_version: str,
        today: date,
        now: datetime,
        minimum_score: Decimal | None = None,
        area_id: int | None = None,
        maximum_rent: Decimal | None = None,
        room_type: str | None = None,
    ) -> int:
        latest_moderation_decision = (
            self._latest_moderation_decision_subquery()
        )
        statement = (
            select(func.count(Vacancy.vacancy_id))
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(
                TenantRentalProfile,
                TenantRentalProfile.profile_id == profile_id,
            )
            .where(
                latest_moderation_decision == "approved",
                *self._vacancy_eligibility_filters(
                    profile_id,
                    consent_version=consent_version,
                    today=today,
                    now=now,
                    minimum_score=minimum_score,
                    area_id=area_id,
                    maximum_rent=maximum_rent,
                    room_type=room_type,
                ),
            )
        )
        return int(self._db.scalar(statement) or 0)

    def list_eligible_vacancies(
        self,
        profile_id: int,
        *,
        consent_version: str,
        today: date,
        now: datetime,
        limit: int,
        offset: int,
        minimum_score: Decimal | None = None,
        area_id: int | None = None,
        maximum_rent: Decimal | None = None,
        room_type: str | None = None,
        scored: bool = False,
    ) -> list[Row]:
        latest_moderation_decision = (
            self._latest_moderation_decision_subquery()
        )
        statement = (
            select(Vacancy, Listing, TenantRentalProfile)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(
                TenantRentalProfile,
                TenantRentalProfile.profile_id == profile_id,
            )
            .options(
                selectinload(TenantRentalProfile.preferred_locations),
                selectinload(TenantRentalProfile.required_amenities),
            )
            .where(
                latest_moderation_decision == "approved",
                *self._vacancy_eligibility_filters(
                    profile_id,
                    consent_version=consent_version,
                    today=today,
                    now=now,
                    minimum_score=minimum_score,
                    area_id=area_id,
                    maximum_rent=maximum_rent,
                    room_type=room_type,
                ),
            )
            .order_by(
                self._score_expression(Vacancy, Listing).desc(),
                Vacancy.availability_date,
                Vacancy.vacancy_id,
            )
            .limit(limit)
            .offset(offset)
        )
        if scored:
            statement = statement.add_columns(*self._score_parts(Vacancy, Listing), self.vacancy_revision())
        return list(self._db.execute(statement).all())

    @staticmethod
    def vacancy_revision():
        return (
            select(func.max(VacancyLifecycleEvent.event_id))
            .where(VacancyLifecycleEvent.vacancy_id == Vacancy.vacancy_id)
            .correlate(Vacancy).scalar_subquery()
        )

    @staticmethod
    def _inventory_is_available(listing):
        blocked = (
            select(RentableSpace.rentable_space_id)
            .outerjoin(Property, Property.property_id == RentableSpace.property_id)
            .where(RentableSpace.rentable_space_id == listing.rentable_space_id)
            .where(or_(RentableSpace.archived_at.is_not(None), Property.archived_at.is_not(None)))
        )
        if listing is Listing:
            blocked = blocked.correlate(Listing)
        return ~blocked.exists()

    def listing_inventory_is_available(self, listing: Listing) -> bool:
        if listing.rentable_space_id is None:
            return True
        return bool(self._db.scalar(select(self._inventory_is_available(listing))))

    def match_is_current(
        self, tenant_id: int, vacancy_id: int, *, consent_version: str, now: datetime,
    ) -> bool:
        statement = (
            select(Vacancy.vacancy_id)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(TenantRentalProfile, TenantRentalProfile.tenant_id == tenant_id)
            .where(
                Vacancy.vacancy_id == vacancy_id, Vacancy.status == "open",
                or_(Vacancy.expires_at.is_(None), Vacancy.expires_at > now),
                Listing.status == "active", Listing.availability_status == "available",
                self._latest_moderation_decision_subquery() == "approved",
                *self._eligibility_filters(Vacancy, Listing, consent_version=consent_version, today=business_date(now)),
            )
        )
        return self._db.scalar(statement) is not None

    def _eligibility_filters(
        self,
        vacancy: Vacancy,
        listing: Listing,
        *,
        consent_version: str,
        today: date,
    ) -> tuple[ColumnElement[bool], ...]:
        listing_has_amenity = (
            select(listing_amenities.c.amenity_id)
            .where(
                listing_amenities.c.listing_id == listing.listing_id,
                listing_amenities.c.amenity_id == tenant_rental_profile_amenities.c.amenity_id,
            )
            .correlate(tenant_rental_profile_amenities, Listing)
            .exists()
        )
        missing_required_amenity = (
            select(tenant_rental_profile_amenities.c.amenity_id)
            .where(
                tenant_rental_profile_amenities.c.profile_id == TenantRentalProfile.profile_id,
                ~listing_has_amenity,
            )
            .correlate(TenantRentalProfile, Listing)
            .exists()
        )
        tenant_role_exists = exists(
            select(1)
            .select_from(UserRole)
            .join(Role, Role.role_id == UserRole.role_id)
            .join(User, User.user_id == UserRole.user_id)
            .where(User.is_suspended.is_(False),
                UserRole.user_id == TenantRentalProfile.tenant_id,
                Role.name == "tenant",
            ),
        )

        move_in_window = (
            self._move_in_date_window_filters() if vacancy is Vacancy else (
                TenantRentalProfile.expected_move_in_date >= vacancy.availability_date,
                TenantRentalProfile.expected_move_in_date <= vacancy.availability_date + timedelta(days=MOVE_IN_WINDOW_DAYS),
            )
        )
        publication = ()
        if get_settings().strict_publication_enabled:
            now = datetime.now(BUSINESS_ZONE)
            if vacancy is Vacancy:
                publication = (ListingRepository.strict_inventory_visible(Vacancy.availability_date, now),)
            elif not ListingRepository(self._db).strict_publication_allows_opening(
                listing.listing_id, vacancy.availability_date, now,
            ):
                return (literal(False),)
        return (
            *publication,
            TenantRentalProfile.tenant_id != listing.landlord_id,
            self._inventory_is_available(listing),
            TenantRentalProfile.participation_status == "active",
            TenantRentalProfile.consent_version == consent_version,
            TenantRentalProfile.consented_at.is_not(None),
            TenantRentalProfile.maximum_budget.is_not(None),
            TenantRentalProfile.maximum_budget > Decimal("0"),
            TenantRentalProfile.maximum_budget >= vacancy.monthly_rent,
            or_(
                TenantRentalProfile.minimum_budget.is_(None),
                TenantRentalProfile.minimum_budget
                <= TenantRentalProfile.maximum_budget,
            ),
            TenantRentalProfile.expected_move_in_date.is_not(None),
            TenantRentalProfile.expected_move_in_date >= today,
            *move_in_window,
            TenantRentalProfile.preferred_locations.any(),
            tenant_role_exists,
            ~missing_required_amenity,
        )

    def _vacancy_eligibility_filters(
        self,
        profile_id: int,
        *,
        consent_version: str,
        today: date,
        now: datetime,
        minimum_score: Decimal | None,
        area_id: int | None,
        maximum_rent: Decimal | None,
        room_type: str | None,
    ) -> tuple[ColumnElement[bool], ...]:
        filters: list[ColumnElement[bool]] = [
            TenantRentalProfile.profile_id == profile_id,
            Vacancy.status == "open",
            or_(Vacancy.expires_at.is_(None), Vacancy.expires_at > now),
            Listing.status == "active",
            Listing.availability_status == "available",
            *self._eligibility_filters(Vacancy, Listing, consent_version=consent_version, today=today),
        ]
        if area_id is not None:
            filters.append(Listing.area_id == area_id)
        if maximum_rent is not None:
            filters.append(Vacancy.monthly_rent <= maximum_rent)
        if room_type is not None:
            filters.append(Listing.room_type == room_type)
        if minimum_score is not None:
            filters.append(
                self._score_expression(Vacancy, Listing) >= minimum_score,
            )
        return tuple(filters)

    def _latest_moderation_decision_subquery(self):
        return (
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

    def _move_in_date_window_filters(self) -> tuple[ColumnElement[bool], ...]:
        expected_move_in = TenantRentalProfile.expected_move_in_date
        dialect_name = self._db.get_bind().dialect.name
        if dialect_name == "sqlite":
            earliest_availability = func.date(
                expected_move_in,
                f"-{MOVE_IN_WINDOW_DAYS} days",
            )
        elif dialect_name == "postgresql":
            earliest_availability = expected_move_in - literal(
                MOVE_IN_WINDOW_DAYS,
            )
        else:
            raise RuntimeError(
                f"Vacancy matching is not supported for {dialect_name}.",
            )
        return (
            Vacancy.availability_date >= earliest_availability,
            Vacancy.availability_date <= expected_move_in,
        )

    def _score_parts(
        self,
        vacancy: Vacancy,
        listing: Listing,
    ) -> tuple[ColumnElement[Any], ...]:
        location_match = exists(
            select(1)
            .select_from(tenant_rental_profile_locations)
            .where(
                tenant_rental_profile_locations.c.profile_id
                == TenantRentalProfile.profile_id,
                tenant_rental_profile_locations.c.area_id == listing.area_id,
            ),
        )
        location_points = case(
            (location_match, literal(Decimal(LOCATION_POINTS))),
            else_=literal(Decimal("0.00")),
        )

        minimum_budget = TenantRentalProfile.minimum_budget
        budget_points = case(
            (
                or_(
                    minimum_budget.is_(None),
                    minimum_budget <= vacancy.monthly_rent,
                ),
                literal(Decimal(BUDGET_POINTS)),
            ),
            else_=(
                literal(Decimal(BUDGET_POINTS))
                * vacancy.monthly_rent
                / minimum_budget
            ),
        )

        room_type_match = or_(
            TenantRentalProfile.preferred_room_type.is_(None),
            TenantRentalProfile.preferred_room_type == listing.room_type,
        )
        room_type_points = case(
            (
                room_type_match,
                literal(Decimal(ACCOMMODATION_TYPE_POINTS)),
            ),
            else_=literal(Decimal("0.00")),
        )

        day_difference = self._move_in_day_difference(
            vacancy.availability_date,
        )
        move_in_points = literal(Decimal(MOVE_IN_DATE_POINTS)) * (
            literal(Decimal(MOVE_IN_WINDOW_DAYS)) - day_difference
        ) / literal(Decimal(MOVE_IN_WINDOW_DAYS))

        return location_points, func.round(budget_points, 2), room_type_points, func.round(move_in_points, 2)

    def _score_expression(self, vacancy, listing) -> ColumnElement[Any]:
        location, budget, accommodation, date_points = self._score_parts(vacancy, listing)
        return func.round(location + budget + accommodation + date_points, 2)

    def _move_in_day_difference(
        self,
        availability_date: date | ColumnElement[Any],
    ) -> ColumnElement[Any]:
        dialect_name = self._db.get_bind().dialect.name
        availability_value = (
            literal(availability_date, type_=Date())
            if isinstance(availability_date, date)
            else availability_date
        )
        if dialect_name == "sqlite":
            return (
                func.julianday(TenantRentalProfile.expected_move_in_date)
                - func.julianday(availability_value)
            )
        if dialect_name == "postgresql":
            return cast(
                TenantRentalProfile.expected_move_in_date
                - availability_value,
                Integer,
            )
        raise RuntimeError(
            f"Vacancy matching is not supported for {dialect_name}.",
        )
