from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from time import perf_counter

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.vacancy_matching_rules import (
    ACCOMMODATION_TYPE_POINTS,
    BUDGET_POINTS,
    LOCATION_POINTS,
    MOVE_IN_DATE_POINTS,
    MOVE_IN_WINDOW_DAYS,
    SCORE_QUANTUM,
)
from app.models.listing import Listing
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.vacancy import Vacancy
from app.repositories.listing_repository import ListingRepository
from app.repositories.tenant_rental_profile_repository import (
    TenantRentalProfileRepository,
)
from app.repositories.vacancy_matching_repository import (
    VacancyMatchingRepository,
)
from app.repositories.vacancy_repository import VacancyRepository
from app.schemas.vacancy_matching import (
    VacancyMatch,
    VacancyMatchCriterion,
    VacancyMatchPage,
    VacancyMatchProfile,
    TenantVacancyMatch,
    TenantVacancyMatchPage,
)
from app.services.trust_verification_service import TrustVerificationService
from app.schemas.trust_verification import PublicTenantTrustIndicators
from app.services.tenant_rental_profile_service import (
    TenantRentalProfileService,
)
from app.services.marketplace_analytics_service import (
    MarketplaceAnalyticsService,
)


class VacancyMatchingError(Exception):
    pass


class VacancyMatchingNotFoundError(VacancyMatchingError):
    pass


class VacancyMatchingForbiddenError(VacancyMatchingError):
    pass


class VacancyMatchingUnavailableError(VacancyMatchingError):
    pass


class VacancyMatchingService:
    LOCATION_POINTS = LOCATION_POINTS
    BUDGET_POINTS = BUDGET_POINTS
    ACCOMMODATION_TYPE_POINTS = ACCOMMODATION_TYPE_POINTS
    MOVE_IN_DATE_POINTS = MOVE_IN_DATE_POINTS
    MOVE_IN_WINDOW_DAYS = MOVE_IN_WINDOW_DAYS
    SCORE_QUANTUM = SCORE_QUANTUM

    def __init__(self, db: Session) -> None:
        self._db = db
        self._vacancies = VacancyRepository(db)
        self._listings = ListingRepository(db)
        self._profiles = VacancyMatchingRepository(db)
        self._tenant_profiles = TenantRentalProfileRepository(db)
        self._trust = TrustVerificationService(db)
        self._analytics = MarketplaceAnalyticsService(db)

    def find_for_landlord(
        self,
        vacancy_id: int,
        landlord_id: int,
        *,
        limit: int,
        offset: int,
        today: date | None = None,
        now: datetime | None = None,
        minimum_score: Decimal | None = None,
    ) -> VacancyMatchPage:
        vacancy = self._vacancies.get_by_id(vacancy_id)
        if vacancy is None:
            raise VacancyMatchingNotFoundError("Vacancy not found.")

        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None:
            raise VacancyMatchingNotFoundError("Room not found.")
        if listing.landlord_id != landlord_id:
            raise VacancyMatchingForbiddenError(
                "Only the listing landlord can view matches for this vacancy.",
            )

        current_time = now or datetime.now()
        if vacancy.status != "open" or self._is_expired(
            vacancy.expires_at,
            current_time,
        ):
            raise VacancyMatchingUnavailableError(
                "Matches are available only for open, unexpired vacancies.",
            )
        if (
            listing.status != "active"
            or listing.availability_status != "available"
            or self._listings.get_latest_moderation_decisions(
                [listing.listing_id],
            ).get(listing.listing_id)
            != "approved"
        ):
            raise VacancyMatchingUnavailableError(
                "Matches are unavailable for a room that is not currently "
                "approved and available.",
            )

        discovery_date = today or date.today()
        consent_version = TenantRentalProfileService.CURRENT_CONSENT_VERSION
        matching_started = perf_counter()
        try:
            total = self._profiles.count_eligible_profiles(
                vacancy,
                listing,
                consent_version=consent_version,
                today=discovery_date,
                minimum_score=minimum_score,
            )
            profiles = self._profiles.list_eligible_profiles(
                vacancy,
                listing,
                consent_version=consent_version,
                today=discovery_date,
                limit=limit,
                offset=offset,
                minimum_score=minimum_score,
            )
        except SQLAlchemyError:
            self._db.rollback()
            raise

        tenant_trust = self._trust.public_tenant_trust_for_users(
            [profile.tenant_id for profile in profiles],
        )
        items = [
            self._score_profile(
                profile,
                vacancy,
                listing,
                tenant_trust=tenant_trust[profile.tenant_id],
            )
            for profile in profiles
        ]
        self._analytics.record_matching_execution(
            "landlord_candidates",
            total,
            [item.compatibility_score for item in items],
            round((perf_counter() - matching_started) * 1000),
            executed_at=current_time,
        )
        return VacancyMatchPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(items) < total,
        )

    def find_for_tenant(
        self,
        tenant_id: int,
        *,
        limit: int,
        offset: int,
        today: date | None = None,
        now: datetime | None = None,
        minimum_score: Decimal | None = None,
        area_id: int | None = None,
        maximum_rent: Decimal | None = None,
        room_type: str | None = None,
    ) -> TenantVacancyMatchPage:
        profile = self._tenant_profiles.get_for_tenant(tenant_id)
        if profile is None:
            raise VacancyMatchingNotFoundError(
                "Tenant rental profile not found.",
            )

        discovery_date = today or date.today()
        if (
            profile.participation_status != "active"
            or profile.consent_version
            != TenantRentalProfileService.CURRENT_CONSENT_VERSION
            or profile.consented_at is None
        ):
            raise VacancyMatchingUnavailableError(
                "Vacancy matches require active Ready-to-Move participation "
                "with current consent.",
            )
        if (
            profile.maximum_budget is None
            or profile.maximum_budget <= Decimal("0")
            or profile.expected_move_in_date is None
            or profile.expected_move_in_date < discovery_date
            or not profile.preferred_locations
            or (
                profile.minimum_budget is not None
                and profile.minimum_budget > profile.maximum_budget
            )
        ):
            raise VacancyMatchingUnavailableError(
                "Complete the required rental profile fields to view matches.",
            )

        current_time = now or datetime.now()
        consent_version = TenantRentalProfileService.CURRENT_CONSENT_VERSION
        matching_started = perf_counter()
        try:
            total = self._profiles.count_eligible_vacancies(
                profile.profile_id,
                consent_version=consent_version,
                today=discovery_date,
                now=current_time,
                minimum_score=minimum_score,
                area_id=area_id,
                maximum_rent=maximum_rent,
                room_type=room_type,
            )
            vacancies = self._profiles.list_eligible_vacancies(
                profile.profile_id,
                consent_version=consent_version,
                today=discovery_date,
                now=current_time,
                limit=limit,
                offset=offset,
                minimum_score=minimum_score,
                area_id=area_id,
                maximum_rent=maximum_rent,
                room_type=room_type,
            )
        except SQLAlchemyError:
            self._db.rollback()
            raise

        trust_by_listing = self._trust.public_trust_for_matching_listings(
            [listing for _, listing, _ in vacancies],
        )
        scored_matches = []
        exposure_inputs = []
        for vacancy, listing, matched_profile in vacancies:
            scored_match = self._score_profile(
                matched_profile,
                vacancy,
                listing,
            )
            scored_matches.append(
                (
                    vacancy.vacancy_id,
                    listing.listing_id,
                    listing.title,
                    listing.area.name,
                    vacancy.monthly_rent,
                    vacancy.availability_date,
                    listing.room_type,
                    listing.updated_at,
                    vacancy.updated_at,
                    scored_match,
                    trust_by_listing[listing.listing_id],
                ),
            )
            exposure_inputs.append(vacancy.vacancy_id)

        exposure_ids = self._analytics.record_match_exposures(
            tenant_id,
            exposure_inputs,
            now=current_time,
        )
        items = []
        for (
            vacancy_id,
            listing_id,
            room_title,
            area_name,
            monthly_rent,
            availability_date,
            room_type,
            listing_updated_at,
            vacancy_updated_at,
            scored_match,
            landlord_trust,
        ) in scored_matches:
            items.append(
                TenantVacancyMatch(
                    match_exposure_id=exposure_ids[vacancy_id],
                    vacancy_id=vacancy_id,
                    listing_id=listing_id,
                    room_title=room_title,
                    area_name=area_name,
                    monthly_rent=monthly_rent,
                    availability_date=availability_date,
                    room_type=room_type,
                    vacancy_status="open",
                    listing_updated_at=listing_updated_at,
                    vacancy_updated_at=vacancy_updated_at,
                    landlord_trust=landlord_trust,
                    compatibility_score=scored_match.compatibility_score,
                    criteria=scored_match.criteria,
                    eligibility_explanations=(
                        scored_match.eligibility_explanations
                    ),
                ),
            )

        self._analytics.record_matching_execution(
            "tenant_discovery",
            total,
            [item.compatibility_score for item in items],
            round((perf_counter() - matching_started) * 1000),
            executed_at=current_time,
        )
        return TenantVacancyMatchPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(items) < total,
        )

    @classmethod
    def _score_profile(
        cls,
        profile: TenantRentalProfile,
        vacancy: Vacancy,
        listing: Listing,
        *,
        tenant_trust: PublicTenantTrustIndicators | None = None,
    ) -> VacancyMatch:
        if (
            profile.maximum_budget is None
            or profile.expected_move_in_date is None
            or not profile.preferred_locations
        ):
            raise RuntimeError(
                "Matching query returned an incomplete tenant profile.",
            )

        location_matches = any(
            area.area_id == listing.area_id
            for area in profile.preferred_locations
        )
        location_points = Decimal(
            cls.LOCATION_POINTS if location_matches else 0,
        )
        if location_matches:
            location_reason = (
                "Location matches one of the tenant's preferred areas."
            )
        else:
            location_reason = (
                "The listing area is not among the tenant's preferred areas."
            )

        rent = Decimal(vacancy.monthly_rent)
        minimum_budget = (
            None
            if profile.minimum_budget is None
            else Decimal(profile.minimum_budget)
        )
        if minimum_budget is None or rent >= minimum_budget:
            budget_points = Decimal(cls.BUDGET_POINTS)
            budget_reason = "Monthly rent is within the tenant's budget."
        else:
            budget_points = (
                Decimal(cls.BUDGET_POINTS)
                * rent
                / minimum_budget
            ).quantize(cls.SCORE_QUANTUM, rounding=ROUND_HALF_UP)
            budget_reason = (
                "Monthly rent is below the tenant's preferred minimum, "
                "but within the maximum budget."
            )

        preferred_room_type = profile.preferred_room_type
        if preferred_room_type is None:
            room_type_points = Decimal(
                cls.ACCOMMODATION_TYPE_POINTS,
            )
            room_type_reason = (
                "No accommodation type preference was set; this criterion "
                "is neutral."
            )
        elif preferred_room_type == listing.room_type:
            room_type_points = Decimal(
                cls.ACCOMMODATION_TYPE_POINTS,
            )
            room_type_reason = "Accommodation type matches."
        else:
            room_type_points = Decimal("0")
            room_type_reason = (
                "Accommodation type does not match the tenant's preference."
            )

        days_after_availability = (
            profile.expected_move_in_date - vacancy.availability_date
        ).days
        move_in_points = (
            Decimal(cls.MOVE_IN_DATE_POINTS)
            * Decimal(
                cls.MOVE_IN_WINDOW_DAYS - days_after_availability,
            )
            / Decimal(cls.MOVE_IN_WINDOW_DAYS)
        ).quantize(cls.SCORE_QUANTUM, rounding=ROUND_HALF_UP)
        if days_after_availability == 0:
            move_in_reason = (
                "Available date matches the expected move-in date."
            )
        else:
            move_in_reason = (
                "Available date is compatible; expected move-in is "
                f"{days_after_availability} days later."
            )

        criteria = [
            VacancyMatchCriterion(
                criterion="location",
                points_awarded=location_points,
                maximum_points=cls.LOCATION_POINTS,
                explanation=location_reason,
            ),
            VacancyMatchCriterion(
                criterion="budget",
                points_awarded=budget_points,
                maximum_points=cls.BUDGET_POINTS,
                explanation=budget_reason,
            ),
            VacancyMatchCriterion(
                criterion="accommodation_type",
                points_awarded=room_type_points,
                maximum_points=cls.ACCOMMODATION_TYPE_POINTS,
                explanation=room_type_reason,
            ),
            VacancyMatchCriterion(
                criterion="move_in_date",
                points_awarded=move_in_points,
                maximum_points=cls.MOVE_IN_DATE_POINTS,
                explanation=move_in_reason,
            ),
        ]
        score = sum(
            (criterion.points_awarded for criterion in criteria),
            start=Decimal("0"),
        ).quantize(cls.SCORE_QUANTUM, rounding=ROUND_HALF_UP)

        return VacancyMatch(
            compatibility_score=score,
            tenant_trust=tenant_trust,
            profile=VacancyMatchProfile(
                preferred_locations=[
                    area.name for area in profile.preferred_locations
                ],
                minimum_budget=profile.minimum_budget,
                maximum_budget=profile.maximum_budget,
                preferred_room_type=preferred_room_type,
                expected_move_in_date=profile.expected_move_in_date,
                expected_duration_months=profile.expected_duration_months,
                required_amenities=[
                    amenity.name for amenity in profile.required_amenities
                ],
            ),
            eligibility_explanations=[
                (
                    "All required amenities are available."
                    if profile.required_amenities
                    else "No required amenities were specified."
                ),
                "Tenant has current Ready-to-Move consent and participation.",
                "Tenant account has the tenant role.",
                "Room listing is approved and available; vacancy is open and "
                "within the move-in window.",
            ],
            criteria=criteria,
        )

    @staticmethod
    def _is_expired(
        expires_at: datetime | None,
        current_time: datetime,
    ) -> bool:
        if expires_at is None:
            return False
        if expires_at.tzinfo is not None and current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=expires_at.tzinfo)
        elif expires_at.tzinfo is None and current_time.tzinfo is not None:
            current_time = current_time.replace(tzinfo=None)
        return expires_at <= current_time
