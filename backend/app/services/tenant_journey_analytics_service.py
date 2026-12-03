from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest
from app.models.lead import Lead, LeadStageHistory
from app.models.role import Role
from app.models.saved_listing import SavedListing
from app.models.tenant_rental_profile import (
    TenantRentalProfile,
    tenant_rental_profile_locations,
)
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.marketplace_analytics import AnalyticsGrain
from app.schemas.tenant_journey_analytics import (
    TenantJourneyAnalyticsResponse,
    TenantJourneyConversion,
    TenantJourneyCounts,
    TenantJourneyDataQuality,
    TenantJourneyEventCoverage,
    TenantJourneyMetrics,
    TenantJourneyMeasurement,
    TenantJourneyPeriod,
)


TENANT_JOURNEY_EVENT_COVERAGE = [
    TenantJourneyEventCoverage(
        event="tenant_registration",
        available=True,
        source="users.created_at and the current tenant role assignment",
        limitation=(
            "Role assignments have no history, so historical role membership "
            "is not available."
        ),
    ),
    TenantJourneyEventCoverage(
        event="rental_profile_creation",
        available=True,
        source="tenant_rental_profiles.created_at",
        limitation="Counts profile records for accounts currently assigned the tenant role.",
    ),
    TenantJourneyEventCoverage(
        event="rental_profile_completion",
        available=False,
        source="Current rental-profile fields",
        limitation=(
            "No completion-transition timestamp exists. Completion rate is "
            "shown as a current field snapshot for profiles created in the "
            "selected period."
        ),
    ),
    TenantJourneyEventCoverage(
        event="ready_to_move_activation",
        available=True,
        source="tenant_rental_profiles.consented_at",
        limitation=(
            "The consent timestamp records activation, but re-consent history "
            "is not retained."
        ),
    ),
    TenantJourneyEventCoverage(
        event="vacancy_discovery",
        available=True,
        source="vacancy_match_exposures",
        limitation=(
            "Counts unique tenant-vacancy match exposures only; public "
            "browse impressions are not recorded."
        ),
    ),
    TenantJourneyEventCoverage(
        event="vacancy_detail_view",
        available=False,
        source="No persisted detail-view event",
        limitation=(
            "A detail-view event must be added before view-to-enquiry "
            "conversion can be measured."
        ),
    ),
    TenantJourneyEventCoverage(
        event="saved_vacancy",
        available=False,
        source="saved_listings stores listing IDs, not vacancy IDs",
        limitation=(
            "Unsave actions delete rows without history; neither a complete "
            "save-event history nor a vacancy-specific save can be recovered."
        ),
    ),
    TenantJourneyEventCoverage(
        event="saved_search_execution",
        available=False,
        source="saved_searches stores search criteria and creation time",
        limitation=(
            "Search execution and result interactions are not recorded; "
            "creating a saved search is not treated as a vacancy discovery."
        ),
    ),
    TenantJourneyEventCoverage(
        event="enquiry_submission",
        available=True,
        source="contact_requests.requested_at",
        limitation="Legacy enquiries without lead-stage history are excluded from viewing conversion.",
    ),
    TenantJourneyEventCoverage(
        event="viewing_arranged",
        available=True,
        source="lead_stage_history.to_stage = VIEWING_SCHEDULED",
        limitation=(
            "Viewing-to-outcome attribution requires a lead linked to a "
            "vacancy."
        ),
    ),
    TenantJourneyEventCoverage(
        event="successful_rental",
        available=True,
        source="occupancies.created_at",
        limitation=(
            "An occupancy is the supporting record; enquiry attribution "
            "requires a matching tenant and vacancy."
        ),
    ),
    TenantJourneyEventCoverage(
        event="accommodation_search_start",
        available=False,
        source="No persisted search-start event",
        limitation=(
            "Registration, profile creation, and first enquiry are not "
            "substituted for the tenant's actual search start."
        ),
    ),
]


class TenantJourneyAnalyticsRangeError(ValueError):
    pass


class TenantJourneyAnalyticsService:
    MAX_RANGE_DAYS = {
        "daily": 366,
        "weekly": 1096,
        "monthly": 3660,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def report(
        self,
        start_date: date,
        end_date: date,
        grain: AnalyticsGrain,
        *,
        now: datetime | None = None,
    ) -> TenantJourneyAnalyticsResponse:
        if end_date < start_date:
            raise TenantJourneyAnalyticsRangeError(
                "end_date must be on or after start_date.",
            )
        if (end_date - start_date).days + 1 > self.MAX_RANGE_DAYS[grain]:
            raise TenantJourneyAnalyticsRangeError(
                f"The selected {grain} range is too large.",
            )

        start_at = datetime.combine(start_date, time.min)
        end_at = datetime.combine(end_date + timedelta(days=1), time.min)
        as_of = now or datetime.now(timezone.utc).replace(tzinfo=None)
        cohort_start_at = self._utc_timestamp_boundary(start_at)
        cohort_end_at = self._utc_timestamp_boundary(end_at)
        tenant_ids = self._tenant_ids()
        profile_cohort = self._profile_cohort(
            tenant_ids,
            cohort_start_at,
            cohort_end_at,
        )

        registrations = self._count(
            select(func.count(func.distinct(User.user_id))).where(
                User.user_id.in_(tenant_ids),
                User.created_at >= cohort_start_at,
                User.created_at < cohort_end_at,
            ),
        )
        profiles_created = self._count(
            select(func.count()).select_from(profile_cohort),
        )
        complete_profiles = self._count(
            select(func.count())
            .select_from(profile_cohort)
            .where(
                profile_cohort.c.maximum_budget.is_not(None),
                profile_cohort.c.expected_move_in_date >= as_of.date(),
                select(tenant_rental_profile_locations.c.profile_id)
                .where(
                    tenant_rental_profile_locations.c.profile_id
                    == profile_cohort.c.profile_id,
                )
                .exists(),
            ),
        )
        activated_profiles = self._count(
            select(func.count())
            .select_from(profile_cohort)
            .where(
                profile_cohort.c.consented_at.is_not(None),
                profile_cohort.c.consented_at
                >= profile_cohort.c.created_at,
                profile_cohort.c.consented_at < cohort_end_at,
            ),
        )
        discoveries = self._count(
            select(func.count())
            .select_from(
                select(
                    VacancyMatchExposure.tenant_id,
                    VacancyMatchExposure.vacancy_id,
                )
                .where(
                    VacancyMatchExposure.tenant_id.in_(tenant_ids),
                    VacancyMatchExposure.exposure_date >= start_date,
                    VacancyMatchExposure.exposure_date <= end_date,
                )
                .distinct()
                .subquery(),
            ),
        )
        saved_listing_records = self._count(
            select(func.count())
            .select_from(
                select(
                    SavedListing.tenant_id,
                    SavedListing.listing_id,
                )
                .where(
                    SavedListing.tenant_id.in_(tenant_ids),
                    SavedListing.created_at >= start_at,
                    SavedListing.created_at < end_at,
                )
                .distinct()
                .subquery(),
            ),
        )
        enquiries = self._enquiry_count(tenant_ids, start_at, end_at)
        viewings_arranged = self._viewing_count(
            tenant_ids,
            start_at,
            end_at,
        )
        successful_rentals = self._occupancy_count(
            tenant_ids,
            start_at,
            end_at,
        )
        enquiry_history_cohort = self._enquiry_history_cohort(
            tenant_ids,
            start_at,
            end_at,
        )
        enquiry_history_count = self._count(
            select(func.count()).select_from(enquiry_history_cohort),
        )
        enquiries_with_viewing = self._enquiries_with_viewing(
            tenant_ids,
            start_at,
            end_at,
        )
        viewing_pairs = self._viewing_pairs(
            tenant_ids,
            start_at,
            end_at,
        )
        eligible_viewing_pairs = self._count(
            select(func.count()).select_from(viewing_pairs),
        )
        successful_viewing_pairs = self._count(
            select(func.count())
            .select_from(
                viewing_pairs.join(
                    Occupancy,
                    (Occupancy.tenant_id == viewing_pairs.c.tenant_id)
                    & (Occupancy.vacancy_id == viewing_pairs.c.vacancy_id),
                ),
            )
            .where(
                Occupancy.created_at >= viewing_pairs.c.viewing_at,
                Occupancy.created_at < end_at,
            ),
        )
        enquiries_without_history = max(
            0,
            enquiries - enquiry_history_count,
        )
        viewing_events_without_vacancy_link = self._count(
            select(func.count(func.distinct(LeadStageHistory.history_id)))
            .select_from(LeadStageHistory)
            .join(Lead, Lead.lead_id == LeadStageHistory.lead_id)
            .join(
                ContactRequest,
                ContactRequest.request_id == Lead.contact_request_id,
            )
            .where(
                Lead.tenant_id.in_(tenant_ids),
                LeadStageHistory.to_stage == "VIEWING_SCHEDULED",
                LeadStageHistory.changed_at >= start_at,
                LeadStageHistory.changed_at < end_at,
                LeadStageHistory.changed_at >= ContactRequest.requested_at,
                Lead.vacancy_id.is_(None),
            ),
        )

        return TenantJourneyAnalyticsResponse(
            reporting_period=TenantJourneyPeriod(
                start_date=start_date,
                end_date=end_date,
                start_at=start_at,
                end_at_exclusive=end_at,
                grain=grain,
                as_of=as_of,
            ),
            counts=TenantJourneyCounts(
                tenant_registrations=registrations,
                rental_profiles_created=profiles_created,
                currently_complete_profiles=complete_profiles,
                ready_to_move_activations=activated_profiles,
                discovered_vacancies=discoveries,
                vacancy_detail_views=None,
                saved_listing_records=saved_listing_records,
                saved_vacancy_events=None,
                enquiries=enquiries,
                viewings_arranged=viewings_arranged,
                successful_rental_outcomes=successful_rentals,
            ),
            metrics=TenantJourneyMetrics(
                profile_completion=self._conversion(
                    complete_profiles,
                    profiles_created,
                    "Current complete profile snapshots among profiles created in the selected period.",
                    measurement="current_snapshot",
                    limitation=(
                        "This is current profile completeness, not a "
                        "historical completion event."
                    ),
                ),
                ready_to_move_activation=self._conversion(
                    activated_profiles,
                    profiles_created,
                    "Profiles created in the selected period with a recorded Ready-to-Move consent by the period end.",
                    measurement="event_cohort",
                    limitation=(
                        "Consent renewals are not separately historized."
                    ),
                ),
                vacancy_detail_to_enquiry=self._unavailable_conversion(
                    "Enquiries after a recorded tenant-vacancy detail view divided by recorded detail views.",
                    "Vacancy detail views are not persisted.",
                ),
                saved_vacancy_to_enquiry=self._unavailable_conversion(
                    "Enquiries after saving the same vacancy divided by vacancy saves.",
                    (
                        "Saved records reference listings rather than "
                        "vacancies, and removal history is not retained."
                    ),
                ),
                enquiry_to_viewing=self._conversion(
                    enquiries_with_viewing,
                    enquiry_history_count,
                    (
                        "Enquiries created in the selected period with a "
                        "recorded viewing-scheduled transition by period end "
                        "divided by period enquiries with lead-stage history."
                    ),
                    measurement="event_cohort",
                    limitation=(
                        "Enquiries without lead-stage history are excluded "
                        "from the denominator and reported separately."
                    ),
                ),
                viewing_to_successful_outcome=self._conversion(
                    successful_viewing_pairs,
                    eligible_viewing_pairs,
                    (
                        "Distinct tenant-vacancy pairs with an occupancy "
                        "created by period end after a scheduled viewing in "
                        "the selected period, divided by distinct linked "
                        "tenant-vacancy pairs with a scheduled viewing."
                    ),
                    measurement="event_cohort",
                    limitation=(
                        "Viewing events without a vacancy link are excluded "
                        "and reported separately."
                    ),
                ),
                tenant_time_to_find_accommodation_days=None,
                tenant_time_to_find_available=False,
                tenant_time_to_find_limitation=(
                    "No tenant search-start event is stored. Registration, "
                    "profile creation, and first enquiry are not reliable "
                    "substitutes."
                ),
            ),
            event_coverage=TENANT_JOURNEY_EVENT_COVERAGE,
            data_quality=TenantJourneyDataQuality(
                enquiries_without_lead_stage_history=enquiries_without_history,
                viewing_events_without_vacancy_link=(
                    viewing_events_without_vacancy_link
                ),
                saved_listing_history_is_complete=False,
                profile_completion_event_available=False,
                ready_to_move_activation_history_is_complete=False,
            ),
        )

    def _tenant_ids(self) -> Any:
        return (
            select(UserRole.user_id)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(Role.name == "tenant")
        )

    def _profile_cohort(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> Any:
        return (
            select(
                TenantRentalProfile.profile_id,
                TenantRentalProfile.tenant_id,
                TenantRentalProfile.created_at,
                TenantRentalProfile.consented_at,
                TenantRentalProfile.maximum_budget,
                TenantRentalProfile.expected_move_in_date,
            )
            .where(
                TenantRentalProfile.tenant_id.in_(tenant_ids),
                TenantRentalProfile.created_at >= start_at,
                TenantRentalProfile.created_at < end_at,
            )
            .subquery()
        )

    def _enquiry_count(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        return self._count(
            select(func.count(ContactRequest.request_id)).where(
                ContactRequest.tenant_id.in_(tenant_ids),
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            ),
        )

    def _viewing_count(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        viewings = (
            select(LeadStageHistory.lead_id)
            .join(Lead, Lead.lead_id == LeadStageHistory.lead_id)
            .join(
                ContactRequest,
                ContactRequest.request_id == Lead.contact_request_id,
            )
            .where(
                Lead.tenant_id.in_(tenant_ids),
                LeadStageHistory.to_stage == "VIEWING_SCHEDULED",
                LeadStageHistory.changed_at >= start_at,
                LeadStageHistory.changed_at < end_at,
                LeadStageHistory.changed_at >= ContactRequest.requested_at,
            )
            .distinct()
            .subquery()
        )
        return self._count(select(func.count()).select_from(viewings))

    def _occupancy_count(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        return self._count(
            select(func.count(Occupancy.occupancy_id)).where(
                Occupancy.tenant_id.in_(tenant_ids),
                Occupancy.created_at >= start_at,
                Occupancy.created_at < end_at,
            ),
        )

    def _enquiry_history_cohort(
        self,
        tenant_ids: Any,
        start_at: datetime,
        period_end_at: datetime,
    ) -> Any:
        return (
            select(ContactRequest.request_id)
            .join(
                Lead,
                Lead.contact_request_id == ContactRequest.request_id,
            )
            .join(
                LeadStageHistory,
                LeadStageHistory.lead_id == Lead.lead_id,
            )
            .where(
                ContactRequest.tenant_id.in_(tenant_ids),
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < period_end_at,
                LeadStageHistory.changed_at >= ContactRequest.requested_at,
                LeadStageHistory.changed_at < period_end_at,
            )
            .distinct()
            .subquery()
        )

    def _enquiries_with_viewing(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        requests = (
            select(ContactRequest.request_id)
            .join(
                Lead,
                Lead.contact_request_id == ContactRequest.request_id,
            )
            .join(
                LeadStageHistory,
                LeadStageHistory.lead_id == Lead.lead_id,
            )
            .where(
                ContactRequest.tenant_id.in_(tenant_ids),
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                LeadStageHistory.to_stage == "VIEWING_SCHEDULED",
                LeadStageHistory.changed_at
                >= ContactRequest.requested_at,
                LeadStageHistory.changed_at < end_at,
            )
            .distinct()
            .subquery()
        )
        return self._count(select(func.count()).select_from(requests))

    def _viewing_pairs(
        self,
        tenant_ids: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> Any:
        return (
            select(
                Lead.tenant_id.label("tenant_id"),
                Lead.vacancy_id.label("vacancy_id"),
                func.min(LeadStageHistory.changed_at).label("viewing_at"),
            )
            .join(
                LeadStageHistory,
                LeadStageHistory.lead_id == Lead.lead_id,
            )
            .join(
                ContactRequest,
                ContactRequest.request_id == Lead.contact_request_id,
            )
            .where(
                Lead.tenant_id.in_(tenant_ids),
                Lead.vacancy_id.is_not(None),
                LeadStageHistory.to_stage == "VIEWING_SCHEDULED",
                LeadStageHistory.changed_at >= start_at,
                LeadStageHistory.changed_at < end_at,
                LeadStageHistory.changed_at >= ContactRequest.requested_at,
            )
            .group_by(Lead.tenant_id, Lead.vacancy_id)
            .subquery()
        )

    def _utc_timestamp_boundary(self, value: datetime) -> datetime:
        if self._db.get_bind().dialect.name == "postgresql":
            return value.replace(tzinfo=timezone.utc)
        return value

    @staticmethod
    def _conversion(
        numerator: int,
        denominator: int,
        definition: str,
        *,
        measurement: TenantJourneyMeasurement,
        limitation: str | None = None,
    ) -> TenantJourneyConversion:
        return TenantJourneyConversion(
            numerator=numerator,
            denominator=denominator,
            rate=numerator / denominator if denominator else None,
            available=True,
            measurement=measurement,
            definition=definition,
            limitation=limitation,
        )

    @staticmethod
    def _unavailable_conversion(
        definition: str,
        limitation: str,
    ) -> TenantJourneyConversion:
        return TenantJourneyConversion(
            numerator=None,
            denominator=None,
            rate=None,
            available=False,
            measurement="unavailable",
            definition=definition,
            limitation=limitation,
        )

    def _count(self, statement: Any) -> int:
        return int(self._db.scalar(statement) or 0)
