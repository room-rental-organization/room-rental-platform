from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Sequence

from sqlalchemy import and_, case, func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.matching_execution import MatchingExecution
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.marketplace_analytics import (
    AnalyticsGrain,
    MarketplaceAnalyticsBucket,
    MarketplaceAnalyticsResponse,
)


METRIC_DEFINITIONS = {
    "registered_tenants": (
        "Current count of users assigned the tenant role; independent of "
        "the selected reporting period."
    ),
    "registered_landlords": (
        "Current count of users assigned the landlord role; independent of "
        "the selected reporting period."
    ),
    "total_rooms": (
        "Current number of listing records. A listing represents a room "
        "record, not a deduplicated physical property."
    ),
    "total_properties": (
        "Unavailable because the schema has no canonical property identifier."
    ),
    "active_vacancies": (
        "Current vacancy records whose stored status is open and whose "
        "expiry is either absent or later than the report's as-of time."
    ),
    "upcoming_vacancies": (
        "Current vacancy records whose stored status is upcoming."
    ),
    "filled_vacancies": (
        "Current vacancy records whose stored status is filled."
    ),
    "cancelled_vacancies": (
        "Current vacancy records whose stored status is cancelled."
    ),
    "expired_vacancies": (
        "Current vacancy records whose stored status is expired."
    ),
    "total_enquiries": (
        "All persisted contact requests, regardless of creation date."
    ),
    "active_enquiries": (
        "Current contact requests with pending or approved status."
    ),
    "vacancies_opened": (
        "Distinct vacancies whose first recorded opened event occurred in "
        "the selected period; resumed events do not count as new openings."
    ),
    "vacancies_filled": (
        "Distinct vacancies whose first recorded filled event occurred in "
        "the selected period."
    ),
    "vacancy_fill_rate_numerator": (
        "Distinct vacancies opened in the selected period and filled by the "
        "exclusive period end."
    ),
    "vacancy_fill_rate_denominator": (
        "Distinct vacancies whose first recorded opening event occurred in "
        "the selected period."
    ),
    "vacancy_fill_rate": (
        "Cohort rate: distinct vacancies first opened in the selected period "
        "and first filled before the exclusive period end, divided by "
        "distinct vacancies first opened in that period. It is null when "
        "the denominator is zero. Reopened/resumed events do not create "
        "another cohort member."
    ),
    "average_time_to_fill_days": (
        "Average elapsed days from a vacancy's first recorded opened event "
        "to its first filled event, for fills in the period with a valid "
        "earlier opening event. Incomplete histories are excluded."
    ),
    "filled_events_without_occupancy": (
        "First filled events in the selected period whose vacancy has no "
        "occupancy record. The event remains in vacancy lifecycle totals, "
        "but is reported as a data-quality exception."
    ),
    "average_landlord_response_hours": (
        "Average time from enquiry creation to the first recorded status "
        "change made by the listing's landlord, for enquiries created in "
        "the period, where the landlord status change occurs before the "
        "exclusive period end. Enquiries without such history are excluded."
    ),
    "vacancy_enquiry_conversion_rate": (
        "Among vacancy-linked enquiries created in the period, the share "
        "with a recorded RENTED lead-stage event by the exclusive period "
        "end. Legacy current lead stages are not treated as historical "
        "conversion events."
    ),
    "tenant_to_vacancy_match_conversion_rate": (
        "Among deduplicated tenant-vacancy match exposures recorded in the "
        "period, the share explicitly linked to an enquiry created by the "
        "exclusive period end."
    ),
    "completed_viewings": (
        "Distinct leads whose first recorded VIEWING_COMPLETED stage event "
        "occurred in the selected period."
    ),
    "reporting_period": (
        "Date filters include both calendar dates. Timestamps are queried "
        "from midnight at start_date inclusive to midnight after end_date "
        "exclusive, interpreted using the platform's UTC timestamp convention. "
        "Weekly buckets start Monday; monthly buckets start on the first "
        "calendar day."
    ),
}


class MarketplaceAnalyticsRangeError(ValueError):
    pass


logger = logging.getLogger(__name__)


class MarketplaceAnalyticsService:
    MAX_RANGE_DAYS = {
        "daily": 366,
        "weekly": 1096,
        "monthly": 3660,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def record_matching_execution(
        self,
        direction: str,
        eligible_candidates: int,
        scores: Sequence[Decimal],
        execution_time_ms: int,
        *,
        executed_at: datetime,
    ) -> None:
        score_ranges = [0, 0, 0, 0, 0]
        score_sum = Decimal("0")
        for score in scores:
            score_sum += score
            if score < 20:
                score_ranges[0] += 1
            elif score < 40:
                score_ranges[1] += 1
            elif score < 60:
                score_ranges[2] += 1
            elif score < 80:
                score_ranges[3] += 1
            else:
                score_ranges[4] += 1

        self._db.add(
            MatchingExecution(
                direction=direction,
                executed_at=executed_at,
                eligible_candidates=eligible_candidates,
                returned_matches=len(scores),
                execution_time_ms=execution_time_ms,
                scored_matches=len(scores),
                score_sum=score_sum,
                score_0_20=score_ranges[0],
                score_20_40=score_ranges[1],
                score_40_60=score_ranges[2],
                score_60_80=score_ranges[3],
                score_80_100=score_ranges[4],
            ),
        )
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        logger.info(
            "Matching execution recorded",
            extra={
                "event_name": "matching_execution_completed",
                "direction": direction,
                "duration_ms": execution_time_ms,
                "eligible_candidates": eligible_candidates,
                "returned_matches": len(scores),
            },
        )

    def record_match_exposures(
        self,
        tenant_id: int,
        vacancy_ids: Sequence[int],
        *,
        now: datetime | None = None,
    ) -> dict[int, int]:
        if not vacancy_ids:
            return {}

        exposed_at = now or datetime.now(timezone.utc).replace(tzinfo=None)
        exposure_date = exposed_at.date()
        rows = [
            {
                "tenant_id": tenant_id,
                "vacancy_id": vacancy_id,
                "exposure_date": exposure_date,
                "exposed_at": exposed_at,
            }
            for vacancy_id in set(vacancy_ids)
        ]
        dialect_name = self._db.get_bind().dialect.name

        try:
            if dialect_name == "postgresql":
                statement = postgresql_insert(VacancyMatchExposure).values(
                    rows,
                )
                statement = statement.on_conflict_do_nothing(
                    constraint=(
                        "vacancy_match_exposures_tenant_vacancy_date_key"
                    ),
                )
            elif dialect_name == "sqlite":
                statement = sqlite_insert(VacancyMatchExposure).values(rows)
                statement = statement.on_conflict_do_nothing(
                    index_elements=[
                        VacancyMatchExposure.tenant_id,
                        VacancyMatchExposure.vacancy_id,
                        VacancyMatchExposure.exposure_date,
                    ],
                )
            else:
                raise RuntimeError(
                    "Match exposure recording requires PostgreSQL or SQLite.",
                )

            exposure_ids = dict(
                self._db.execute(
                    statement.returning(
                        VacancyMatchExposure.vacancy_id,
                        VacancyMatchExposure.exposure_id,
                    ),
                ).all(),
            )
            requested_vacancy_ids = {
                vacancy_id for vacancy_id in vacancy_ids
            }
            missing_vacancy_ids = requested_vacancy_ids - exposure_ids.keys()
            if missing_vacancy_ids:
                exposure_ids.update(
                    self._db.execute(
                        select(
                            VacancyMatchExposure.vacancy_id,
                            VacancyMatchExposure.exposure_id,
                        ).where(
                            VacancyMatchExposure.tenant_id == tenant_id,
                            VacancyMatchExposure.exposure_date
                            == exposure_date,
                            VacancyMatchExposure.vacancy_id.in_(
                                missing_vacancy_ids,
                            ),
                        ),
                    ).all(),
                )
            self._db.commit()
            return exposure_ids
        except SQLAlchemyError:
            self._db.rollback()
            raise

    def report(
        self,
        start_date: date,
        end_date: date,
        grain: AnalyticsGrain,
        *,
        now: datetime | None = None,
    ) -> MarketplaceAnalyticsResponse:
        if end_date < start_date:
            raise MarketplaceAnalyticsRangeError(
                "end_date must be on or after start_date.",
            )
        if (end_date - start_date).days + 1 > self.MAX_RANGE_DAYS[grain]:
            raise MarketplaceAnalyticsRangeError(
                f"The selected {grain} range is too large.",
            )

        start_at = datetime.combine(start_date, time.min)
        end_at = datetime.combine(end_date + timedelta(days=1), time.min)
        as_of = now or datetime.now(timezone.utc).replace(tzinfo=None)

        first_open = self._first_vacancy_event("opened", "first_open_at")
        first_fill = self._first_vacancy_event("filled", "first_fill_at")
        open_count = self._count(
            select(func.count()).select_from(first_open).where(
                first_open.c.first_open_at >= start_at,
                first_open.c.first_open_at < end_at,
            ),
        )
        fill_count = self._count(
            select(func.count()).select_from(first_fill).where(
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
            ),
        )
        filled_open_cohort = self._count(
            select(func.count())
            .select_from(first_open.join(
                first_fill,
                first_open.c.vacancy_id == first_fill.c.vacancy_id,
            ))
            .where(
                first_open.c.first_open_at >= start_at,
                first_open.c.first_open_at < end_at,
                first_fill.c.first_fill_at >= first_open.c.first_open_at,
                first_fill.c.first_fill_at < end_at,
            ),
        )

        completed_viewings = self._first_viewing_completion()
        completed_viewing_count = self._count(
            select(func.count()).select_from(completed_viewings).where(
                completed_viewings.c.completed_at >= start_at,
                completed_viewings.c.completed_at < end_at,
            ),
        )
        enquiries_count = self._count(
            select(func.count()).select_from(ContactRequest).where(
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            ),
        )
        response_hours, responded_enquiries = self._average_response_hours(
            start_at,
            end_at,
        )
        fill_days, valid_fill_count = self._average_time_to_fill(
            first_open,
            first_fill,
            start_at,
            end_at,
        )
        missing_open_count = self._count(
            select(func.count())
            .select_from(
                first_fill.outerjoin(
                    first_open,
                    first_fill.c.vacancy_id == first_open.c.vacancy_id,
                ),
            )
            .where(
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
                case(
                    (
                        first_open.c.first_open_at.is_(None),
                        True,
                    ),
                    (
                        first_open.c.first_open_at
                        > first_fill.c.first_fill_at,
                        True,
                    ),
                    else_=False,
                ),
            ),
        )
        missing_occupancy_count = self._count(
            select(func.count())
            .select_from(
                first_fill.outerjoin(
                    Occupancy,
                    Occupancy.vacancy_id == first_fill.c.vacancy_id,
                ),
            )
            .where(
                first_fill.c.first_fill_at >= start_at,
                first_fill.c.first_fill_at < end_at,
                Occupancy.occupancy_id.is_(None),
            ),
        )
        enquiry_without_lead_history = self._enquiries_without_lead_history(
            start_at,
            end_at,
        )
        enquiry_without_response = max(
            0,
            enquiries_count - responded_enquiries,
        )
        enquiry_conversion_rate = self._vacancy_enquiry_conversion_rate(
            start_at,
            end_at,
        )
        match_conversion_rate = self._match_conversion_rate(
            start_at,
            end_at,
        )
        inventory = self._inventory(as_of)

        bucket_counts = self._bucket_counts(
            start_at,
            end_at,
            grain,
        )
        buckets = self._build_buckets(start_date, end_date, grain)
        for bucket in buckets:
            for key, counts in bucket_counts.items():
                if bucket.bucket_start in counts:
                    setattr(bucket, key, counts[bucket.bucket_start])

        return MarketplaceAnalyticsResponse(
            reporting_period={
                "start_date": start_date,
                "end_date": end_date,
                "start_at": start_at,
                "end_at_exclusive": end_at,
                "grain": grain,
            },
            inventory=inventory,
            metrics={
                "vacancies_opened": open_count,
                "vacancies_filled": fill_count,
                "vacancy_fill_rate_numerator": filled_open_cohort,
                "vacancy_fill_rate_denominator": open_count,
                "enquiries": enquiries_count,
                "completed_viewings": completed_viewing_count,
                "average_time_to_fill_days": fill_days
                if valid_fill_count
                else None,
                "average_landlord_response_hours": response_hours,
                "vacancy_fill_rate": (
                    filled_open_cohort / open_count if open_count else None
                ),
                "vacancy_enquiry_conversion_rate": enquiry_conversion_rate,
                "tenant_to_vacancy_match_conversion_rate": (
                    match_conversion_rate
                ),
            },
            data_quality={
                "fills_without_prior_open_event": missing_open_count,
                "filled_events_without_occupancy": missing_occupancy_count,
                "enquiries_without_lead_history": (
                    enquiry_without_lead_history
                ),
                "enquiries_without_landlord_response_record": (
                    enquiry_without_response
                ),
            },
            buckets=buckets,
            metric_definitions=METRIC_DEFINITIONS,
        )

    def _inventory(self, as_of: datetime) -> dict[str, Any]:
        role_counts = dict(
            self._db.execute(
                select(Role.name, func.count(func.distinct(UserRole.user_id)))
                .join(UserRole, UserRole.role_id == Role.role_id)
                .group_by(Role.name),
            ).all(),
        )
        vacancy_counts = dict(
            self._db.execute(
                select(Vacancy.status, func.count(Vacancy.vacancy_id))
                .group_by(Vacancy.status),
            ).all(),
        )
        total_enquiries = self._count(
            select(func.count()).select_from(ContactRequest),
        )
        active_enquiries = self._count(
            select(func.count()).select_from(ContactRequest).where(
                ContactRequest.status.in_(("pending", "approved")),
            ),
        )
        return {
            "as_of": as_of,
            "registered_tenants": role_counts.get("tenant", 0),
            "registered_landlords": role_counts.get("landlord", 0),
            "total_rooms": self._count(select(func.count()).select_from(Listing)),
            "total_properties": None,
            "property_count_available": False,
            "property_count_note": (
                "No canonical property identifier exists; listing records "
                "are counted as rooms and are not deduplicated into properties."
            ),
            "active_vacancies": self._count(
                select(func.count()).select_from(Vacancy).where(
                    Vacancy.status == "open",
                    (Vacancy.expires_at.is_(None))
                    | (Vacancy.expires_at > as_of),
                ),
            ),
            "upcoming_vacancies": vacancy_counts.get("upcoming", 0),
            "filled_vacancies": vacancy_counts.get("filled", 0),
            "cancelled_vacancies": vacancy_counts.get("cancelled", 0),
            "expired_vacancies": vacancy_counts.get("expired", 0),
            "total_enquiries": total_enquiries,
            "active_enquiries": active_enquiries,
        }

    def _average_time_to_fill(
        self,
        first_open: Any,
        first_fill: Any,
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[float | None, int]:
        valid_fills = (
            select(
                first_open.c.first_open_at,
                first_fill.c.first_fill_at,
            )
            .select_from(
                first_open.join(
                    first_fill,
                    first_open.c.vacancy_id == first_fill.c.vacancy_id,
                ),
            )
            .subquery("valid_vacancy_fills")
        )
        dialect_name = self._db.get_bind().dialect.name
        if dialect_name == "sqlite":
            duration_days = (
                func.julianday(valid_fills.c.first_fill_at)
                - func.julianday(valid_fills.c.first_open_at)
            )
        else:
            duration_days = func.extract(
                "epoch",
                valid_fills.c.first_fill_at - valid_fills.c.first_open_at,
            ) / 86400
        row = self._db.execute(
            select(
                func.avg(duration_days),
                func.count(),
            )
            .select_from(valid_fills)
            .where(
                valid_fills.c.first_fill_at >= start_at,
                valid_fills.c.first_fill_at < end_at,
                valid_fills.c.first_fill_at >= valid_fills.c.first_open_at,
            ),
        ).one()
        average = float(row[0]) if row[0] is not None else None
        return average, int(row[1])

    def _average_response_hours(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> tuple[float | None, int]:
        first_response = (
            select(
                ContactRequest.request_id.label("request_id"),
                ContactRequest.requested_at.label("requested_at"),
                func.min(ContactRequestHistory.changed_at).label(
                    "first_response_at",
                ),
            )
            .join(
                Listing,
                Listing.listing_id == ContactRequest.listing_id,
            )
            .join(
                ContactRequestHistory,
                and_(
                    ContactRequestHistory.request_id
                    == ContactRequest.request_id,
                    ContactRequestHistory.actor_user_id
                    == Listing.landlord_id,
                    ContactRequestHistory.changed_at
                    >= ContactRequest.requested_at,
                    ContactRequestHistory.changed_at < end_at,
                ),
            )
            .where(
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            )
            .group_by(
                ContactRequest.request_id,
                ContactRequest.requested_at,
            )
            .subquery()
        )
        if self._db.get_bind().dialect.name == "sqlite":
            elapsed_hours = (
                func.julianday(first_response.c.first_response_at)
                - func.julianday(first_response.c.requested_at)
            ) * 24
        else:
            elapsed_hours = func.extract(
                "epoch",
                first_response.c.first_response_at
                - first_response.c.requested_at,
            ) / 3600
        row = self._db.execute(
            select(func.avg(elapsed_hours), func.count()).select_from(
                first_response,
            ),
        ).one()
        return (
            float(row[0]) if row[0] is not None else None,
            int(row[1]),
        )

    def _vacancy_enquiry_conversion_rate(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> float | None:
        eligible = (
            select(ContactRequest.request_id, ContactRequest.requested_at)
            .where(
                ContactRequest.vacancy_id.is_not(None),
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
            )
            .subquery()
        )
        denominator = self._count(
            select(func.count()).select_from(eligible),
        )
        if not denominator:
            return None
        converted = self._count(
            select(func.count(func.distinct(eligible.c.request_id)))
            .select_from(
                eligible.join(
                    Lead,
                    Lead.contact_request_id == eligible.c.request_id,
                ).join(
                    LeadStageHistory,
                    LeadStageHistory.lead_id == Lead.lead_id,
                ),
            )
            .where(
                LeadStageHistory.to_stage == "RENTED",
                LeadStageHistory.changed_at >= eligible.c.requested_at,
                LeadStageHistory.changed_at < end_at,
            ),
        )
        return converted / denominator

    def _match_conversion_rate(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> float | None:
        denominator = self._count(
            select(func.count()).select_from(VacancyMatchExposure).where(
                VacancyMatchExposure.exposed_at >= start_at,
                VacancyMatchExposure.exposed_at < end_at,
            ),
        )
        if not denominator:
            return None
        converted = self._count(
            select(func.count(func.distinct(
                VacancyMatchExposure.exposure_id,
            )))
            .select_from(VacancyMatchExposure)
            .join(
                ContactRequest,
                ContactRequest.match_exposure_id
                == VacancyMatchExposure.exposure_id,
            )
            .where(
                VacancyMatchExposure.exposed_at >= start_at,
                VacancyMatchExposure.exposed_at < end_at,
                ContactRequest.requested_at >= VacancyMatchExposure.exposed_at,
                ContactRequest.requested_at < end_at,
            ),
        )
        return converted / denominator

    def _enquiries_without_lead_history(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> int:
        return self._count(
            select(func.count())
            .select_from(ContactRequest)
            .where(
                ContactRequest.requested_at >= start_at,
                ContactRequest.requested_at < end_at,
                ~select(LeadStageHistory.history_id)
                .join(Lead, Lead.lead_id == LeadStageHistory.lead_id)
                .where(
                    Lead.contact_request_id == ContactRequest.request_id,
                    LeadStageHistory.changed_at < end_at,
                )
                .exists(),
            ),
        )

    def _bucket_counts(
        self,
        start_at: datetime,
        end_at: datetime,
        grain: AnalyticsGrain,
    ) -> dict[str, dict[date, int]]:
        first_open = self._first_vacancy_event("opened", "first_open_at")
        first_fill = self._first_vacancy_event("filled", "first_fill_at")
        first_viewing = self._first_viewing_completion()
        buckets = {
            "tenant_registrations": self._grouped_count(
                self._registration_query("tenant", start_at, end_at),
                "event_at",
                grain,
            ),
            "landlord_registrations": self._grouped_count(
                self._registration_query("landlord", start_at, end_at),
                "event_at",
                grain,
            ),
            "vacancies_opened": self._grouped_count(
                select(
                    first_open.c.first_open_at.label("event_at"),
                    first_open.c.vacancy_id.label("record_id"),
                ).where(
                    first_open.c.first_open_at >= start_at,
                    first_open.c.first_open_at < end_at,
                ).subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
            "vacancies_filled": self._grouped_count(
                select(
                    first_fill.c.first_fill_at.label("event_at"),
                    first_fill.c.vacancy_id.label("record_id"),
                ).where(
                    first_fill.c.first_fill_at >= start_at,
                    first_fill.c.first_fill_at < end_at,
                ).subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
            "enquiries": self._grouped_count(
                select(
                    ContactRequest.requested_at.label("event_at"),
                    ContactRequest.request_id.label("record_id"),
                )
                .where(
                    ContactRequest.requested_at >= start_at,
                    ContactRequest.requested_at < end_at,
                )
                .subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
            "completed_viewings": self._grouped_count(
                select(
                    first_viewing.c.completed_at.label("event_at"),
                    first_viewing.c.lead_id.label("record_id"),
                ).where(
                    first_viewing.c.completed_at >= start_at,
                    first_viewing.c.completed_at < end_at,
                ).subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
            "match_exposures": self._grouped_count(
                select(
                    VacancyMatchExposure.exposed_at.label("event_at"),
                    VacancyMatchExposure.exposure_id.label("record_id"),
                )
                .where(
                    VacancyMatchExposure.exposed_at >= start_at,
                    VacancyMatchExposure.exposed_at < end_at,
                )
                .subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
            "match_conversions": self._grouped_count(
                select(
                    VacancyMatchExposure.exposed_at.label("event_at"),
                    VacancyMatchExposure.exposure_id.label("record_id"),
                )
                .join(
                    ContactRequest,
                    ContactRequest.match_exposure_id
                    == VacancyMatchExposure.exposure_id,
                )
                .where(
                    VacancyMatchExposure.exposed_at >= start_at,
                    VacancyMatchExposure.exposed_at < end_at,
                    ContactRequest.requested_at
                    >= VacancyMatchExposure.exposed_at,
                    ContactRequest.requested_at < end_at,
                )
                .subquery(),
                "event_at",
                grain,
                distinct_column="record_id",
            ),
        }
        return buckets

    def _registration_query(
        self,
        role_name: str,
        start_at: datetime,
        end_at: datetime,
    ) -> Any:
        if self._db.get_bind().dialect.name == "postgresql":
            start_at = start_at.replace(tzinfo=timezone.utc)
            end_at = end_at.replace(tzinfo=timezone.utc)
        return (
            select(
                User.created_at.label("event_at"),
                User.user_id.label("record_id"),
            )
            .join(UserRole, UserRole.user_id == User.user_id)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(
                Role.name == role_name,
                User.created_at >= start_at,
                User.created_at < end_at,
            )
            .subquery()
        )

    def _grouped_count(
        self,
        source: Any,
        timestamp_column: Any,
        grain: AnalyticsGrain,
        *,
        distinct_column: str | None = None,
    ) -> dict[date, int]:
        timestamp = (
            getattr(source.c, timestamp_column)
            if isinstance(timestamp_column, str)
            else timestamp_column
        )
        bucket = self._bucket_expression(timestamp, grain)
        record = (
            getattr(source.c, distinct_column)
            if distinct_column is not None
            else source.c.record_id
        )
        rows = self._db.execute(
            select(bucket.label("bucket"), func.count(func.distinct(record)))
            .select_from(source)
            .group_by(bucket),
        ).all()
        return {
            self._as_date(row[0]): int(row[1])
            for row in rows
            if row[0] is not None
        }

    def _bucket_expression(self, timestamp: Any, grain: AnalyticsGrain) -> Any:
        dialect_name = self._db.get_bind().dialect.name
        if dialect_name == "sqlite":
            if grain == "daily":
                return func.date(timestamp)
            if grain == "weekly":
                return func.date(timestamp, "weekday 0", "-6 days")
            return func.strftime("%Y-%m-01", timestamp)
        return func.date_trunc(grain, timestamp)

    def _build_buckets(
        self,
        start_date: date,
        end_date: date,
        grain: AnalyticsGrain,
    ) -> list[MarketplaceAnalyticsBucket]:
        current = self._bucket_start(start_date, grain)
        final = self._bucket_start(end_date, grain)
        result: list[MarketplaceAnalyticsBucket] = []
        while current <= final:
            result.append(MarketplaceAnalyticsBucket(bucket_start=current))
            if grain == "daily":
                current += timedelta(days=1)
            elif grain == "weekly":
                current += timedelta(days=7)
            elif current.month == 12:
                current = date(current.year + 1, 1, 1)
            else:
                current = date(current.year, current.month + 1, 1)
        return result

    @staticmethod
    def _bucket_start(value: date, grain: AnalyticsGrain) -> date:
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

    def _first_vacancy_event(self, event_type: str, alias: str) -> Any:
        timestamp = func.min(VacancyLifecycleEvent.occurred_at).label(alias)
        return (
            select(VacancyLifecycleEvent.vacancy_id, timestamp)
            .where(VacancyLifecycleEvent.event_type == event_type)
            .group_by(VacancyLifecycleEvent.vacancy_id)
            .subquery()
        )

    def _first_viewing_completion(self) -> Any:
        return (
            select(
                LeadStageHistory.lead_id.label("lead_id"),
                func.min(LeadStageHistory.changed_at).label("completed_at"),
            )
            .where(LeadStageHistory.to_stage == "VIEWING_COMPLETED")
            .group_by(LeadStageHistory.lead_id)
            .subquery()
        )

    def _count(self, statement: Any) -> int:
        return int(self._db.scalar(statement) or 0)
