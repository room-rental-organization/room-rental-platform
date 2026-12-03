from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.schemas.landlord_performance_analytics import (
    LandlordAnalyticsDataQuality,
    LandlordAnalyticsGrain,
    LandlordAnalyticsPeriod,
    LandlordAnalyticsScope,
    LandlordPerformanceAnalyticsResponse,
    LandlordPerformanceBucket,
    LandlordPerformanceMetrics,
    LandlordVacancyPerformance,
)


METRIC_DEFINITIONS = {
    "current_open_vacancies": (
        "Current owned vacancies with open status and no expiry at or before "
        "the report's as-of time. Independent of the selected date range."
    ),
    "upcoming_vacancies": (
        "Current owned vacancies whose stored status is upcoming. "
        "Independent of the selected date range."
    ),
    "filled_vacancies": (
        "Current owned vacancies whose stored status is filled. "
        "Independent of the selected date range."
    ),
    "average_time_to_fill_days": (
        "Average elapsed days from the first recorded opened event to the "
        "first recorded filled event for owned vacancies filled during the "
        "selected period. Incomplete or invalid event histories are excluded."
    ),
    "enquiries": (
        "Contact requests for owned listings created during the selected "
        "period, including legacy requests not linked to a vacancy."
    ),
    "relevant_vacancies": (
        "Distinct owned vacancies with a recorded open-state interval that "
        "overlaps the selected period. Paused intervals are excluded."
    ),
    "average_enquiries_per_vacancy": (
        "Vacancy-linked enquiries created during the selected period for "
        "relevant vacancies divided by the number of relevant vacancies. "
        "Vacancies with zero enquiries are included; null when none qualify."
    ),
    "viewing_conversion_rate": (
        "Share of vacancy-linked enquiries created during the selected "
        "period for relevant vacancies that have a recorded completed-viewing "
        "stage by the exclusive period end. Null when there are no eligible "
        "enquiries."
    ),
    "average_enquiry_response_hours": (
        "Average elapsed time from enquiry creation to the first status "
        "change recorded by the listing's landlord, for enquiries created "
        "during the selected period and responded to before its exclusive "
        "end. Enquiries without response history are excluded."
    ),
    "enquiries_without_response_history": (
        "Selected-period enquiries without a recorded landlord response by "
        "the exclusive period end."
    ),
    "active_interested_tenants": (
        "Current distinct tenants with an owned lead in INTERESTED stage and "
        "without an open dispute. Tenant identities are not returned."
    ),
    "unresolved_enquiries": (
        "Current pending or approved contact requests without a terminal "
        "RENTED/UNSUCCESSFUL lead outcome, including leads with an open "
        "dispute. Independent of the selected date range."
    ),
    "delayed_enquiry_responses": (
        "Selected-period enquiries whose first landlord response took at "
        "least 48 hours, or had no landlord response by the report end despite "
        "being at least 48 hours old."
    ),
    "reporting_period": (
        "Date filters include both calendar dates. Event timestamps use "
        "start-date midnight inclusive and midnight after end-date exclusive "
        "in the platform's UTC convention. Weekly buckets start Monday; "
        "monthly buckets start on the first calendar day."
    ),
}

INSIGHT_RULES = {
    "few_enquiries": (
        "A relevant vacancy has zero selected-period enquiries, or fewer "
        "enquiries than the same-period relevant-vacancy average."
    ),
    "high_interest_low_viewing_conversion": (
        "A vacancy's enquiry count is above the same-period average and its "
        "viewing conversion is below the aggregate same-period rate."
    ),
    "delayed_responses": (
        "At least one selected-period enquiry took 48 hours or more to receive "
        "its first landlord status change, or had no landlord response by "
        "period end after being open for at least 48 hours."
    ),
    "longer_time_to_fill": (
        "The vacancy's valid selected-period time-to-fill exceeds the "
        "same-period average for valid completed fills."
    ),
}

PREFERENCE_LIMITATION_NOTE = (
    "Budget and location are not identified as causes of low interest: the "
    "platform does not retain no-match/search-impression reasons that would "
    "support that conclusion."
)


class LandlordPerformanceRangeError(ValueError):
    pass


class LandlordAnalyticsListingNotFoundError(LookupError):
    pass


class LandlordPerformanceAnalyticsService:
    MAX_RANGE_DAYS = {
        "daily": 366,
        "weekly": 1096,
        "monthly": 3660,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def report(
        self,
        landlord_id: int,
        start_date: date,
        end_date: date,
        grain: LandlordAnalyticsGrain,
        *,
        listing_id: int | None = None,
        property_listing_id: int | None = None,
        now: datetime | None = None,
    ) -> LandlordPerformanceAnalyticsResponse:
        if listing_id is not None and property_listing_id is not None:
            raise LandlordPerformanceRangeError(
                "Choose either a room listing or a property scope.",
            )
        if end_date < start_date:
            raise LandlordPerformanceRangeError(
                "end_date must be on or after start_date.",
            )
        if (end_date - start_date).days + 1 > self.MAX_RANGE_DAYS[grain]:
            raise LandlordPerformanceRangeError(
                f"The selected {grain} range is too large.",
            )

        start_at = datetime.combine(start_date, time.min)
        end_at = datetime.combine(end_date + timedelta(days=1), time.min)
        as_of = now or datetime.now(timezone.utc).replace(tzinfo=None)
        listing_title = self._validate_listing_scope(
            landlord_id,
            listing_id,
        )
        property_group = self._validate_property_scope(
            landlord_id,
            property_listing_id,
        )
        conditions = self._listing_conditions(
            landlord_id,
            listing_id,
            property_group,
        )

        first_open = self._first_vacancy_event("opened", "first_open_at")
        first_fill = self._first_vacancy_event("filled", "first_fill_at")
        open_intervals = self._open_intervals()
        relevant = self._relevant_vacancies(
            first_open,
            first_fill,
            open_intervals,
            conditions,
            start_at,
            end_at,
        )
        relevant_count = self._count(
            select(func.count()).select_from(relevant),
        )

        current_open = self._count(
            select(func.count())
            .select_from(Vacancy)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .where(
                *conditions,
                Vacancy.status == "open",
                or_(
                    Vacancy.expires_at.is_(None),
                    Vacancy.expires_at > as_of,
                ),
            ),
        )
        upcoming = self._count(
            select(func.count())
            .select_from(Vacancy)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .where(*conditions, Vacancy.status == "upcoming"),
        )
        filled = self._count(
            select(func.count())
            .select_from(Vacancy)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .where(*conditions, Vacancy.status == "filled"),
        )

        total_enquiries = self._count(
            select(func.count())
            .select_from(ContactRequest)
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .where(
                *conditions,
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            ),
        )
        unlinked_enquiries = self._count(
            select(func.count())
            .select_from(ContactRequest)
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .where(
                *conditions,
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                ContactRequest.vacancy_id.is_(None),
            ),
        )
        enquiry_counts = self._enquiry_counts_by_vacancy(
            relevant,
            start_at,
            end_at,
        )
        eligible_enquiries = sum(enquiry_counts.values())
        viewing_counts = self._viewing_counts_by_vacancy(
            relevant,
            start_at,
            end_at,
        )
        completed_viewings = sum(viewing_counts.values())

        response_rows = self._landlord_response_rows(
            landlord_id,
            conditions,
            start_at,
            end_at,
        )
        response_stats = self._response_stats(response_rows)
        response_by_vacancy = self._response_stats_by_vacancy(
            response_rows,
            relevant,
        )
        delayed_by_vacancy = self._delayed_responses_by_vacancy(
            response_rows,
            relevant,
        )
        (
            unanswered_delayed_by_vacancy,
            unanswered_delayed_count,
        ) = self._delayed_unanswered_by_vacancy(
            landlord_id,
            conditions,
            start_at,
            end_at,
            as_of,
        )
        for vacancy_id, count in unanswered_delayed_by_vacancy.items():
            delayed_by_vacancy[vacancy_id] = (
                delayed_by_vacancy.get(vacancy_id, 0) + count
            )
        average_fill_days, fill_days_by_vacancy, missing_fill_history = (
            self._fill_metrics(
                first_open,
                first_fill,
                conditions,
                start_at,
                end_at,
            )
        )
        missing_occupancy = self._fills_without_occupancy(
            first_fill,
            conditions,
            start_at,
            end_at,
        )
        interested_tenants = self._active_interested_tenants(conditions)
        unresolved_enquiries = self._unresolved_enquiries(conditions)
        vacancies = self._vacancy_rows(
            relevant,
            enquiry_counts,
            viewing_counts,
            response_by_vacancy,
            fill_days_by_vacancy,
            delayed_by_vacancy,
            average_enquiries=(
                eligible_enquiries / relevant_count
                if relevant_count
                else None
            ),
            average_viewing_conversion=(
                completed_viewings / eligible_enquiries
                if eligible_enquiries
                else None
            ),
            average_fill_days=average_fill_days,
        )
        buckets = self._buckets(
            first_open,
            first_fill,
            conditions,
            start_date,
            end_date,
            start_at,
            end_at,
            grain,
        )
        response_count = response_stats["response_count"]

        return LandlordPerformanceAnalyticsResponse(
            as_of=as_of,
            reporting_period=LandlordAnalyticsPeriod(
                start_date=start_date,
                end_date=end_date,
                start_at=start_at,
                end_at_exclusive=end_at,
                grain=grain,
            ),
            scope=LandlordAnalyticsScope(
                scope=(
                    "listing"
                    if listing_id is not None
                    else "property"
                    if property_listing_id is not None
                    else "landlord"
                ),
                listing_id=listing_id,
                listing_title=listing_title,
                property_address=(
                    property_group[1] if property_group is not None else None
                ),
                scope_note=(
                    "Property scope groups the landlord's room listings by "
                    "Google Place ID, falling back to exact stored address."
                    if property_listing_id is not None
                    else "Room-listing scope includes only the selected listing."
                    if listing_id is not None
                    else "Landlord scope includes only listings you own."
                ),
            ),
            metrics=LandlordPerformanceMetrics(
                current_open_vacancies=current_open,
                upcoming_vacancies=upcoming,
                filled_vacancies=filled,
                enquiries=total_enquiries,
                relevant_vacancies=relevant_count,
                average_enquiries_per_vacancy=(
                    eligible_enquiries / relevant_count
                    if relevant_count
                    else None
                ),
                completed_viewings=completed_viewings,
                viewing_conversion_rate=(
                    completed_viewings / eligible_enquiries
                    if eligible_enquiries
                    else None
                ),
                average_time_to_fill_days=average_fill_days,
                average_enquiry_response_hours=(
                    response_stats["average_response_hours"]
                ),
                active_interested_tenants=interested_tenants,
                unresolved_enquiries=unresolved_enquiries,
                delayed_enquiry_responses=(
                    int(response_stats["delayed_response_count"] or 0)
                    + unanswered_delayed_count
                ),
            ),
            vacancies=vacancies,
            buckets=buckets,
            data_quality=LandlordAnalyticsDataQuality(
                enquiries_without_vacancy_link=unlinked_enquiries,
                enquiries_without_response_history=max(
                    0,
                    total_enquiries - response_count,
                ),
                fills_without_valid_open_history=missing_fill_history,
                filled_vacancies_without_occupancy=missing_occupancy,
                preference_limitation_available=False,
                preference_limitation_note=PREFERENCE_LIMITATION_NOTE,
            ),
            metric_definitions=METRIC_DEFINITIONS,
            insight_rules=INSIGHT_RULES,
        )

    def _validate_listing_scope(
        self,
        landlord_id: int,
        listing_id: int | None,
    ) -> str | None:
        if listing_id is None:
            return None
        title = self._db.scalar(
            select(Listing.title).where(
                Listing.listing_id == listing_id,
                Listing.landlord_id == landlord_id,
            ),
        )
        if title is None:
            raise LandlordAnalyticsListingNotFoundError
        return title

    def _validate_property_scope(
        self,
        landlord_id: int,
        property_listing_id: int | None,
    ) -> tuple[str | None, str] | None:
        if property_listing_id is None:
            return None
        listing = self._db.execute(
            select(Listing.google_place_id, Listing.address).where(
                Listing.listing_id == property_listing_id,
                Listing.landlord_id == landlord_id,
            ),
        ).one_or_none()
        if listing is None:
            raise LandlordAnalyticsListingNotFoundError
        return listing.google_place_id, listing.address

    @staticmethod
    def _listing_conditions(
        landlord_id: int,
        listing_id: int | None,
        property_group: tuple[str | None, str] | None,
    ) -> list[Any]:
        conditions: list[Any] = [Listing.landlord_id == landlord_id]
        if listing_id is not None:
            conditions.append(Listing.listing_id == listing_id)
        if property_group is not None:
            place_id, address = property_group
            if place_id is not None:
                conditions.append(Listing.google_place_id == place_id)
            else:
                conditions.extend(
                    (
                        Listing.google_place_id.is_(None),
                        Listing.address == address,
                    ),
                )
        return conditions

    def _first_vacancy_event(self, event_type: str, alias: str) -> Any:
        return (
            select(
                VacancyLifecycleEvent.vacancy_id,
                func.min(VacancyLifecycleEvent.occurred_at).label(alias),
            )
            .where(
                VacancyLifecycleEvent.new_status
                == {"opened": "open", "filled": "filled"}[event_type],
            )
            .group_by(VacancyLifecycleEvent.vacancy_id)
            .subquery()
        )

    @staticmethod
    def _open_intervals() -> Any:
        ordered_events = (
            select(
                VacancyLifecycleEvent.vacancy_id.label("vacancy_id"),
                VacancyLifecycleEvent.new_status.label("new_status"),
                VacancyLifecycleEvent.occurred_at.label("opened_at"),
                func.lead(VacancyLifecycleEvent.occurred_at)
                .over(
                    partition_by=VacancyLifecycleEvent.vacancy_id,
                    order_by=(
                        VacancyLifecycleEvent.occurred_at,
                        VacancyLifecycleEvent.event_id,
                    ),
                )
                .label("next_event_at"),
            )
            .subquery()
        )
        return (
            select(
                ordered_events.c.vacancy_id,
                ordered_events.c.opened_at,
                ordered_events.c.next_event_at,
            )
            .where(ordered_events.c.new_status == "open")
            .subquery()
        )

    @staticmethod
    def _relevant_vacancies(
        first_open: Any,
        first_fill: Any,
        open_intervals: Any,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
    ) -> Any:
        period_open_interval = (
            select(open_intervals.c.vacancy_id)
            .where(
                open_intervals.c.vacancy_id == Vacancy.vacancy_id,
                open_intervals.c.opened_at < end_at,
                or_(
                    open_intervals.c.next_event_at.is_(None),
                    open_intervals.c.next_event_at > start_at,
                ),
            )
            .exists()
        )
        return (
            select(
                Vacancy.vacancy_id.label("vacancy_id"),
                Vacancy.listing_id.label("listing_id"),
                Listing.title.label("listing_title"),
                Vacancy.availability_date.label("availability_date"),
                Vacancy.status.label("current_status"),
                first_open.c.first_open_at.label("first_open_at"),
                first_fill.c.first_fill_at.label("first_fill_at"),
            )
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(
                first_open,
                first_open.c.vacancy_id == Vacancy.vacancy_id,
            )
            .outerjoin(
                first_fill,
                first_fill.c.vacancy_id == Vacancy.vacancy_id,
            )
            .where(
                *conditions,
                period_open_interval,
            )
            .subquery()
        )

    def _enquiry_counts_by_vacancy(
        self,
        relevant: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> dict[int, int]:
        rows = self._db.execute(
            select(
                relevant.c.vacancy_id,
                func.count(ContactRequest.request_id),
            )
            .select_from(
                relevant.join(
                    ContactRequest,
                    and_(
                        ContactRequest.vacancy_id == relevant.c.vacancy_id,
                        ContactRequest.requested_at
                        >= relevant.c.first_open_at,
                    ),
                ),
            )
            .where(
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            )
            .group_by(relevant.c.vacancy_id),
        )
        return {int(vacancy_id): int(count) for vacancy_id, count in rows}

    def _viewing_counts_by_vacancy(
        self,
        relevant: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> dict[int, int]:
        first_viewing = (
            select(
                LeadStageHistory.lead_id.label("lead_id"),
                func.min(LeadStageHistory.changed_at).label("completed_at"),
            )
            .where(LeadStageHistory.to_stage == "VIEWING_COMPLETED")
            .group_by(LeadStageHistory.lead_id)
            .subquery()
        )
        rows = self._db.execute(
            select(
                relevant.c.vacancy_id,
                func.count(func.distinct(Lead.lead_id)),
            )
            .select_from(
                relevant.join(
                    ContactRequest,
                    and_(
                        ContactRequest.vacancy_id == relevant.c.vacancy_id,
                        ContactRequest.requested_at
                        >= relevant.c.first_open_at,
                    ),
                )
                .join(
                    Lead,
                    Lead.contact_request_id == ContactRequest.request_id,
                )
                .join(
                    first_viewing,
                    first_viewing.c.lead_id == Lead.lead_id,
                ),
            )
            .where(
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                first_viewing.c.completed_at >= ContactRequest.requested_at,
                first_viewing.c.completed_at < end_at,
            )
            .group_by(relevant.c.vacancy_id),
        )
        return {int(vacancy_id): int(count) for vacancy_id, count in rows}

    def _landlord_response_rows(
        self,
        landlord_id: int,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
    ) -> Any:
        return (
            select(
                ContactRequest.request_id.label("request_id"),
                ContactRequest.vacancy_id.label("vacancy_id"),
                ContactRequest.requested_at.label("requested_at"),
                func.min(ContactRequestHistory.changed_at).label(
                    "responded_at",
                ),
            )
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .join(
                ContactRequestHistory,
                ContactRequestHistory.request_id
                == ContactRequest.request_id,
            )
            .where(
                *conditions,
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                ContactRequestHistory.actor_user_id == landlord_id,
                ContactRequestHistory.changed_at
                >= ContactRequest.requested_at,
                ContactRequestHistory.changed_at < end_at,
            )
            .group_by(
                ContactRequest.request_id,
                ContactRequest.vacancy_id,
                ContactRequest.requested_at,
            )
            .subquery()
        )

    def _response_stats(self, response_rows: Any) -> dict[str, int | float | None]:
        hours = self._hours_between(
            response_rows.c.responded_at,
            response_rows.c.requested_at,
        )
        result = self._db.execute(
            select(
                func.avg(hours),
                func.count(response_rows.c.request_id),
                func.coalesce(
                    func.sum(case((hours >= 48, 1), else_=0)),
                    0,
                ),
            ),
        ).one()
        return {
            "average_response_hours": (
                float(result[0]) if result[0] is not None else None
            ),
            "response_count": int(result[1] or 0),
            "delayed_response_count": int(result[2] or 0),
        }

    def _response_stats_by_vacancy(
        self,
        response_rows: Any,
        relevant: Any,
    ) -> dict[int, float]:
        hours = self._hours_between(
            response_rows.c.responded_at,
            response_rows.c.requested_at,
        )
        rows = self._db.execute(
            select(
                response_rows.c.vacancy_id,
                func.avg(hours),
            )
            .select_from(
                response_rows.join(
                    relevant,
                    relevant.c.vacancy_id == response_rows.c.vacancy_id,
                ),
            )
            .group_by(response_rows.c.vacancy_id),
        )
        return {
            int(vacancy_id): float(average)
            for vacancy_id, average in rows
            if vacancy_id is not None and average is not None
        }

    def _delayed_responses_by_vacancy(
        self,
        response_rows: Any,
        relevant: Any,
    ) -> dict[int, int]:
        hours = self._hours_between(
            response_rows.c.responded_at,
            response_rows.c.requested_at,
        )
        rows = self._db.execute(
            select(
                response_rows.c.vacancy_id,
                func.count(response_rows.c.request_id),
            )
            .select_from(
                response_rows.join(
                    relevant,
                    relevant.c.vacancy_id == response_rows.c.vacancy_id,
                ),
            )
            .where(hours >= 48)
            .group_by(response_rows.c.vacancy_id),
        )
        return {
            int(vacancy_id): int(count)
            for vacancy_id, count in rows
            if vacancy_id is not None
        }

    def _delayed_unanswered_by_vacancy(
        self,
        landlord_id: int,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
        as_of: datetime,
    ) -> tuple[dict[int, int], int]:
        cutoff = min(as_of, end_at) - timedelta(hours=48)
        landlord_response_before_end = select(
            ContactRequestHistory.history_id,
        ).where(
            ContactRequestHistory.request_id == ContactRequest.request_id,
            ContactRequestHistory.actor_user_id == landlord_id,
            ContactRequestHistory.changed_at < end_at,
        )
        closed_before_delay = select(
            ContactRequestHistory.history_id,
        ).where(
            ContactRequestHistory.request_id == ContactRequest.request_id,
            ContactRequestHistory.to_status.in_(
                ("rejected", "cancelled", "closed"),
            ),
            ContactRequestHistory.changed_at <= cutoff,
        )
        rows = self._db.execute(
            select(
                ContactRequest.vacancy_id,
                func.count(ContactRequest.request_id),
            )
            .select_from(ContactRequest)
            .join(
                Listing,
                Listing.listing_id == ContactRequest.listing_id,
            )
            .where(
                *conditions,
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                ContactRequest.requested_at <= cutoff,
                ~landlord_response_before_end.exists(),
                ~closed_before_delay.exists(),
            )
            .group_by(ContactRequest.vacancy_id),
        )
        by_vacancy: dict[int, int] = {}
        total = 0
        for vacancy_id, count in rows:
            total += int(count)
            if vacancy_id is not None:
                by_vacancy[int(vacancy_id)] = int(count)
        return by_vacancy, total

    def _fill_metrics(
        self,
        first_open: Any,
        first_fill: Any,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[float | None, dict[int, float], int]:
        fill_days = self._days_between(
            first_fill.c.first_fill_at,
            first_open.c.first_open_at,
        )
        rows = self._db.execute(
            select(
                Vacancy.vacancy_id,
                fill_days.label("fill_days"),
            )
            .select_from(Vacancy)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(
                first_fill,
                first_fill.c.vacancy_id == Vacancy.vacancy_id,
            )
            .outerjoin(
                first_open,
                first_open.c.vacancy_id == Vacancy.vacancy_id,
            )
            .where(
                *conditions,
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
                first_open.c.first_open_at.is_not(None),
                first_open.c.first_open_at <= first_fill.c.first_fill_at,
            ),
        )
        fill_days_by_vacancy = {
            int(vacancy_id): float(days)
            for vacancy_id, days in rows
            if days is not None
        }
        average = (
            sum(fill_days_by_vacancy.values()) / len(fill_days_by_vacancy)
            if fill_days_by_vacancy
            else None
        )
        invalid_fills = self._count(
            select(func.count())
            .select_from(
                first_fill.outerjoin(
                    first_open,
                    first_open.c.vacancy_id == first_fill.c.vacancy_id,
                )
                .join(
                    Vacancy,
                    Vacancy.vacancy_id == first_fill.c.vacancy_id,
                )
                .join(Listing, Listing.listing_id == Vacancy.listing_id),
            )
            .where(
                *conditions,
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
                or_(
                    first_open.c.first_open_at.is_(None),
                    first_open.c.first_open_at > first_fill.c.first_fill_at,
                ),
            ),
        )
        return average, fill_days_by_vacancy, invalid_fills

    def _fills_without_occupancy(
        self,
        first_fill: Any,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        return self._count(
            select(func.count())
            .select_from(
                first_fill.join(
                    Vacancy,
                    Vacancy.vacancy_id == first_fill.c.vacancy_id,
                )
                .join(
                    Listing,
                    Listing.listing_id == Vacancy.listing_id,
                )
                .outerjoin(
                    Occupancy,
                    Occupancy.vacancy_id == Vacancy.vacancy_id,
                ),
            )
            .where(
                *conditions,
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
                Occupancy.occupancy_id.is_(None),
            ),
        )

    def _active_interested_tenants(self, conditions: list[Any]) -> int:
        return self._count(
            select(func.count(func.distinct(Lead.tenant_id)))
            .select_from(Lead)
            .join(Listing, Listing.listing_id == Lead.listing_id)
            .where(
                *conditions,
                Lead.stage == "INTERESTED",
                Lead.dispute_status != "open",
            ),
        )

    def _unresolved_enquiries(self, conditions: list[Any]) -> int:
        return self._count(
            select(func.count(ContactRequest.request_id))
            .select_from(ContactRequest)
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .outerjoin(
                Lead,
                Lead.contact_request_id == ContactRequest.request_id,
            )
            .where(
                *conditions,
                ContactRequest.status.in_(("pending", "approved")),
                or_(
                    Lead.lead_id.is_(None),
                    Lead.stage.notin_(("RENTED", "UNSUCCESSFUL")),
                    Lead.dispute_status == "open",
                ),
            ),
        )

    def _vacancy_rows(
        self,
        relevant: Any,
        enquiry_counts: dict[int, int],
        viewing_counts: dict[int, int],
        response_by_vacancy: dict[int, float],
        fill_days_by_vacancy: dict[int, float],
        delayed_by_vacancy: dict[int, int],
        *,
        average_enquiries: float | None,
        average_viewing_conversion: float | None,
        average_fill_days: float | None,
    ) -> list[LandlordVacancyPerformance]:
        rows = self._db.execute(
            select(
                relevant.c.vacancy_id,
                relevant.c.listing_id,
                relevant.c.listing_title,
                relevant.c.availability_date,
                relevant.c.current_status,
            ).order_by(
                relevant.c.first_open_at,
                relevant.c.vacancy_id,
            ),
        )
        result: list[LandlordVacancyPerformance] = []
        for row in rows:
            vacancy_id = int(row.vacancy_id)
            enquiries = enquiry_counts.get(vacancy_id, 0)
            viewings = viewing_counts.get(vacancy_id, 0)
            conversion = viewings / enquiries if enquiries else None
            insights: list[str] = []
            if enquiries == 0 or (
                average_enquiries is not None
                and enquiries < average_enquiries
            ):
                insights.append("few_enquiries")
            if (
                average_viewing_conversion is not None
                and enquiries > (average_enquiries or 0)
                and conversion is not None
                and conversion < average_viewing_conversion
            ):
                insights.append("high_interest_low_viewing_conversion")
            if delayed_by_vacancy.get(vacancy_id, 0):
                insights.append("delayed_responses")
            fill_days = fill_days_by_vacancy.get(vacancy_id)
            if (
                fill_days is not None
                and average_fill_days is not None
                and fill_days > average_fill_days
            ):
                insights.append("longer_time_to_fill")
            result.append(
                LandlordVacancyPerformance(
                    vacancy_id=vacancy_id,
                    listing_id=int(row.listing_id),
                    listing_title=row.listing_title,
                    availability_date=row.availability_date,
                    current_status=row.current_status,
                    enquiries=enquiries,
                    completed_viewings=viewings,
                    viewing_conversion_rate=conversion,
                    average_response_hours=response_by_vacancy.get(
                        vacancy_id,
                    ),
                    time_to_fill_days=fill_days,
                    insights=insights,
                ),
            )
        return result

    def _buckets(
        self,
        first_open: Any,
        first_fill: Any,
        conditions: list[Any],
        start_date: date,
        end_date: date,
        start_at: datetime,
        end_at: datetime,
        grain: LandlordAnalyticsGrain,
    ) -> list[LandlordPerformanceBucket]:
        grouped: dict[str, dict[date, int]] = {
            "vacancies_opened": self._grouped_event_counts(
                first_open,
                "first_open_at",
                conditions,
                start_at,
                end_at,
                grain,
            ),
            "vacancies_filled": self._grouped_event_counts(
                first_fill,
                "first_fill_at",
                conditions,
                start_at,
                end_at,
                grain,
            ),
            "enquiries": self._grouped_enquiries(
                conditions,
                start_at,
                end_at,
                grain,
            ),
            "completed_viewings": self._grouped_viewings(
                conditions,
                start_at,
                end_at,
                grain,
            ),
        }
        current = self._bucket_start(start_date, grain)
        final = self._bucket_start(end_date, grain)
        buckets: list[LandlordPerformanceBucket] = []
        while current <= final:
            buckets.append(
                LandlordPerformanceBucket(
                    bucket_start=current,
                    **{
                        key: counts.get(current, 0)
                        for key, counts in grouped.items()
                    },
                ),
            )
            if grain == "daily":
                current += timedelta(days=1)
            elif grain == "weekly":
                current += timedelta(days=7)
            elif current.month == 12:
                current = date(current.year + 1, 1, 1)
            else:
                current = date(current.year, current.month + 1, 1)
        return buckets

    def _grouped_event_counts(
        self,
        source: Any,
        timestamp_name: str,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
        grain: LandlordAnalyticsGrain,
    ) -> dict[date, int]:
        timestamp = getattr(source.c, timestamp_name)
        bucket = self._bucket_expression(timestamp, grain)
        rows = self._db.execute(
            select(bucket, func.count(source.c.vacancy_id))
            .select_from(
                source.join(
                    Vacancy,
                    Vacancy.vacancy_id == source.c.vacancy_id,
                ).join(
                    Listing,
                    Listing.listing_id == Vacancy.listing_id,
                ),
            )
            .where(*conditions, timestamp >= start_at, timestamp < end_at)
            .group_by(bucket),
        )
        return {self._as_date(value): int(count) for value, count in rows}

    def _grouped_enquiries(
        self,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
        grain: LandlordAnalyticsGrain,
    ) -> dict[date, int]:
        bucket = self._bucket_expression(ContactRequest.requested_at, grain)
        rows = self._db.execute(
            select(bucket, func.count(ContactRequest.request_id))
            .select_from(ContactRequest)
            .join(
                Listing,
                Listing.listing_id == ContactRequest.listing_id,
            )
            .where(
                *conditions,
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            )
            .group_by(bucket),
        )
        return {self._as_date(value): int(count) for value, count in rows}

    def _grouped_viewings(
        self,
        conditions: list[Any],
        start_at: datetime,
        end_at: datetime,
        grain: LandlordAnalyticsGrain,
    ) -> dict[date, int]:
        first_viewing = (
            select(
                LeadStageHistory.lead_id.label("lead_id"),
                func.min(LeadStageHistory.changed_at).label("completed_at"),
            )
            .where(LeadStageHistory.to_stage == "VIEWING_COMPLETED")
            .group_by(LeadStageHistory.lead_id)
            .subquery()
        )
        bucket = self._bucket_expression(
            first_viewing.c.completed_at,
            grain,
        )
        rows = self._db.execute(
            select(bucket, func.count(func.distinct(Lead.lead_id)))
            .select_from(
                first_viewing.join(
                    Lead,
                    Lead.lead_id == first_viewing.c.lead_id,
                ).join(
                    Listing,
                    Listing.listing_id == Lead.listing_id,
                ),
            )
            .where(
                *conditions,
                first_viewing.c.completed_at >= start_at,
                first_viewing.c.completed_at < end_at,
            )
            .group_by(bucket),
        )
        return {self._as_date(value): int(count) for value, count in rows}

    def _bucket_expression(
        self,
        timestamp: Any,
        grain: LandlordAnalyticsGrain,
    ) -> Any:
        if self._db.get_bind().dialect.name == "sqlite":
            if grain == "daily":
                return func.date(timestamp)
            if grain == "weekly":
                return func.date(timestamp, "weekday 0", "-6 days")
            return func.strftime("%Y-%m-01", timestamp)
        return func.date_trunc(
            {"daily": "day", "weekly": "week", "monthly": "month"}[grain],
            timestamp,
        )

    def _hours_between(self, later: Any, earlier: Any) -> Any:
        if self._db.get_bind().dialect.name == "sqlite":
            return (func.julianday(later) - func.julianday(earlier)) * 24
        return func.extract("epoch", later - earlier) / 3600

    def _days_between(self, later: Any, earlier: Any) -> Any:
        if self._db.get_bind().dialect.name == "sqlite":
            return func.julianday(later) - func.julianday(earlier)
        return func.extract("epoch", later - earlier) / 86400

    @staticmethod
    def _bucket_start(value: date, grain: LandlordAnalyticsGrain) -> date:
        if grain == "daily":
            return value
        if grain == "weekly":
            return value - timedelta(days=value.weekday())
        return value.replace(day=1)

    @staticmethod
    def _as_date(value: Any) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(str(value))

    def _count(self, statement: Any) -> int:
        return int(self._db.scalar(statement) or 0)
