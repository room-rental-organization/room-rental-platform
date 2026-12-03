from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing
from app.models.matching_execution import MatchingExecution
from app.models.rental_interest_notification import (
    NotificationDeliveryAttempt,
    RentalInterestNotification,
)
from app.models.role import Role
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.matching_notification_analytics import (
    AnalyticsConversion,
    AnalyticsEventCoverage,
    MatchingAnalytics,
    MatchingNotificationAnalyticsResponse,
    MatchingNotificationPeriod,
    MatchingScoreRange,
    NotificationAnalytics,
    NotificationChannelAnalytics,
)
from app.schemas.marketplace_analytics import AnalyticsGrain


MATCHING_NOTIFICATION_EVENT_COVERAGE = [
    AnalyticsEventCoverage(
        event="matching_execution",
        available=True,
        source="matching_executions",
        limitation=(
            "Aggregate timing, candidate counts, and score distributions are "
            "available only for runs recorded after this instrumentation."
        ),
    ),
    AnalyticsEventCoverage(
        event="match_to_enquiry",
        available=True,
        source="vacancy_match_exposures and linked contact requests",
        limitation=(
            "Exposure records are deduplicated to one tenant-vacancy pair "
            "per day; conversions require an explicit exposure link."
        ),
    ),
    AnalyticsEventCoverage(
        event="match_to_viewing",
        available=True,
        source="exposure-linked requests and lead-stage history",
        limitation=(
            "Only scheduled viewings linked to the same tenant and vacancy "
            "are counted."
        ),
    ),
    AnalyticsEventCoverage(
        event="match_to_successful_rental",
        available=True,
        source="exposure-linked requests and occupancy records",
        limitation=(
            "A matching occupancy for the same tenant and vacancy is "
            "required; enquiries and lead stages alone are not outcomes."
        ),
    ),
    AnalyticsEventCoverage(
        event="match_invalidation",
        available=False,
        source="No dated match invalidation event",
        limitation=(
            "Currently stale exposures are identified from current vacancy "
            "and listing status, not from a historical invalidation event."
        ),
    ),
    AnalyticsEventCoverage(
        event="notification_delivery",
        available=True,
        source="notification_delivery_attempts",
        limitation=(
            "WhatsApp provider-confirmed delivery is distinct from provider "
            "acceptance; in-app success means the notification was persisted "
            "for display, not read."
        ),
    ),
    AnalyticsEventCoverage(
        event="notification_vacancy_view",
        available=False,
        source="No notification-click or vacancy-detail-view event",
        limitation=(
            "In-app read timestamps do not prove a linked vacancy was viewed."
        ),
    ),
    AnalyticsEventCoverage(
        event="notification_duplicate_suppression_count",
        available=False,
        source=(
            "Unique outbox event keys and recipient/event notification "
            "constraints"
        ),
        limitation=(
            "Duplicate creation is prevented, but rejected duplicate "
            "attempts are not counted."
        ),
    ),
]


class MatchingNotificationAnalyticsRangeError(ValueError):
    pass


class MatchingNotificationAnalyticsService:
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
    ) -> MatchingNotificationAnalyticsResponse:
        if end_date < start_date:
            raise MatchingNotificationAnalyticsRangeError(
                "end_date must be on or after start_date.",
            )
        if (
            (end_date - start_date).days + 1
            > self.MAX_RANGE_DAYS[grain]
        ):
            raise MatchingNotificationAnalyticsRangeError(
                f"The selected {grain} range is too large.",
            )

        start_at = datetime.combine(start_date, time.min)
        end_at = datetime.combine(end_date + timedelta(days=1), time.min)
        as_of = now or datetime.now(timezone.utc).replace(tzinfo=None)
        return MatchingNotificationAnalyticsResponse(
            reporting_period=MatchingNotificationPeriod(
                start_date=start_date,
                end_date=end_date,
                start_at=start_at,
                end_at_exclusive=end_at,
                grain=grain,
                as_of=as_of,
            ),
            matching=self._matching_metrics(start_at, end_at, as_of),
            notifications=self._notification_metrics(start_at, end_at),
            event_coverage=MATCHING_NOTIFICATION_EVENT_COVERAGE,
        )

    def _matching_metrics(
        self,
        start_at: datetime,
        end_at: datetime,
        as_of: datetime,
    ) -> MatchingAnalytics:
        execution_stats = self._db.execute(
            select(
                func.count(MatchingExecution.execution_id),
                func.coalesce(func.sum(MatchingExecution.returned_matches), 0),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                MatchingExecution.direction
                                == "tenant_discovery",
                                MatchingExecution.eligible_candidates,
                            ),
                            else_=0,
                        ),
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                MatchingExecution.direction
                                == "landlord_candidates",
                                MatchingExecution.eligible_candidates,
                            ),
                            else_=0,
                        ),
                    ),
                    0,
                ),
                func.avg(MatchingExecution.execution_time_ms),
                func.sum(MatchingExecution.score_sum),
                func.sum(MatchingExecution.scored_matches),
                func.coalesce(func.sum(MatchingExecution.score_0_20), 0),
                func.coalesce(func.sum(MatchingExecution.score_20_40), 0),
                func.coalesce(func.sum(MatchingExecution.score_40_60), 0),
                func.coalesce(func.sum(MatchingExecution.score_60_80), 0),
                func.coalesce(func.sum(MatchingExecution.score_80_100), 0),
            ).where(
                MatchingExecution.executed_at >= start_at,
                MatchingExecution.executed_at < end_at,
            ),
        ).one()
        exposure_cohort = (
            select(
                VacancyMatchExposure.exposure_id,
                VacancyMatchExposure.tenant_id,
                VacancyMatchExposure.vacancy_id,
                VacancyMatchExposure.exposed_at,
            )
            .where(
                VacancyMatchExposure.exposed_at >= start_at,
                VacancyMatchExposure.exposed_at < end_at,
            )
            .subquery()
        )
        exposure_count = self._count(
            select(func.count()).select_from(exposure_cohort),
        )
        stale_count = self._count(
            select(func.count(func.distinct(exposure_cohort.c.exposure_id)))
            .select_from(
                exposure_cohort.join(
                    Vacancy,
                    Vacancy.vacancy_id == exposure_cohort.c.vacancy_id,
                ).join(
                    Listing,
                    Listing.listing_id == Vacancy.listing_id,
                ),
            )
            .where(
                or_(
                    Vacancy.status != "open",
                    and_(
                        Vacancy.expires_at.is_not(None),
                        Vacancy.expires_at <= as_of,
                    ),
                    Listing.status != "active",
                    Listing.availability_status != "available",
                ),
            ),
        )
        match_to_enquiry = self._match_conversion(
            exposure_cohort,
            exposure_count,
            end_at,
            "enquiry",
        )
        match_to_viewing = self._match_conversion(
            exposure_cohort,
            exposure_count,
            end_at,
            "viewing",
        )
        match_to_rental = self._match_conversion(
            exposure_cohort,
            exposure_count,
            end_at,
            "rental",
        )
        score_count = int(execution_stats[6] or 0)
        score_ranges = [
            MatchingScoreRange(
                label="0-19",
                minimum_inclusive=0,
                maximum_exclusive=20,
                matches=int(execution_stats[7] or 0),
            ),
            MatchingScoreRange(
                label="20-39",
                minimum_inclusive=20,
                maximum_exclusive=40,
                matches=int(execution_stats[8] or 0),
            ),
            MatchingScoreRange(
                label="40-59",
                minimum_inclusive=40,
                maximum_exclusive=60,
                matches=int(execution_stats[9] or 0),
            ),
            MatchingScoreRange(
                label="60-79",
                minimum_inclusive=60,
                maximum_exclusive=80,
                matches=int(execution_stats[10] or 0),
            ),
            MatchingScoreRange(
                label="80-100",
                minimum_inclusive=80,
                maximum_exclusive=None,
                matches=int(execution_stats[11] or 0),
            ),
        ]
        return MatchingAnalytics(
            total_matches_generated=int(execution_stats[1] or 0),
            matches_by_score_range=score_ranges,
            average_compatibility_score=(
                float(execution_stats[5]) / score_count
                if score_count and execution_stats[5] is not None
                else None
            ),
            eligible_tenant_candidates=int(execution_stats[2] or 0),
            eligible_vacancy_candidates=int(execution_stats[3] or 0),
            matching_executions=int(execution_stats[0] or 0),
            average_execution_time_ms=(
                float(execution_stats[4])
                if execution_stats[4] is not None
                else None
            ),
            currently_stale_matches=stale_count,
            match_to_enquiry=match_to_enquiry,
            match_to_viewing=match_to_viewing,
            match_to_successful_rental=match_to_rental,
            historical_run_metrics_available=bool(execution_stats[0]),
            historical_run_metrics_limitation=(
                "Run-level measures include successful matching calls "
                "recorded after instrumentation. Match and score totals cover "
                "returned page results; eligible candidates are summed per "
                "run and are not unique people or vacancies."
            ),
        )

    def _match_conversion(
        self,
        exposures: Any,
        denominator: int,
        end_at: datetime,
        stage: str,
    ) -> AnalyticsConversion:
        linked_request = (
            select(ContactRequest.request_id)
            .where(
                ContactRequest.match_exposure_id == exposures.c.exposure_id,
                ContactRequest.tenant_id == exposures.c.tenant_id,
                ContactRequest.vacancy_id == exposures.c.vacancy_id,
                ContactRequest.requested_at >= exposures.c.exposed_at,
                ContactRequest.requested_at < end_at,
            )
            .correlate(exposures)
        )
        if stage == "enquiry":
            converted = linked_request.exists()
            definition = (
                "Distinct match exposures in the reporting period followed "
                "by a contact request explicitly linked to the same tenant "
                "and vacancy before period end, divided by all exposures "
                "in the period."
            )
        elif stage == "viewing":
            scheduled_viewing = (
                select(LeadStageHistory.history_id)
                .join(Lead, Lead.lead_id == LeadStageHistory.lead_id)
                .join(
                    ContactRequest,
                    ContactRequest.request_id == Lead.contact_request_id,
                )
                .where(
                    ContactRequest.match_exposure_id
                    == exposures.c.exposure_id,
                    ContactRequest.tenant_id == exposures.c.tenant_id,
                    ContactRequest.vacancy_id == exposures.c.vacancy_id,
                    ContactRequest.requested_at >= exposures.c.exposed_at,
                    ContactRequest.requested_at < end_at,
                    Lead.tenant_id == exposures.c.tenant_id,
                    Lead.vacancy_id == exposures.c.vacancy_id,
                    LeadStageHistory.to_stage == "VIEWING_SCHEDULED",
                    LeadStageHistory.changed_at
                    >= ContactRequest.requested_at,
                    LeadStageHistory.changed_at < end_at,
                )
                .correlate(exposures)
                .exists()
            )
            converted = scheduled_viewing
            definition = (
                "Distinct match exposures in the reporting period followed "
                "by an explicitly linked enquiry and scheduled viewing for "
                "the same tenant and vacancy before period end, divided by "
                "all exposures in the period."
            )
        else:
            successful_occupancy = (
                select(Occupancy.occupancy_id)
                .join(
                    ContactRequest,
                    and_(
                        ContactRequest.tenant_id == Occupancy.tenant_id,
                        ContactRequest.vacancy_id == Occupancy.vacancy_id,
                    ),
                )
                .where(
                    ContactRequest.match_exposure_id
                    == exposures.c.exposure_id,
                    ContactRequest.tenant_id == exposures.c.tenant_id,
                    ContactRequest.vacancy_id == exposures.c.vacancy_id,
                    ContactRequest.requested_at >= exposures.c.exposed_at,
                    ContactRequest.requested_at < end_at,
                    Occupancy.created_at >= ContactRequest.requested_at,
                    Occupancy.created_at < end_at,
                )
                .correlate(exposures)
                .exists()
            )
            converted = successful_occupancy
            definition = (
                "Distinct match exposures in the reporting period followed "
                "by a linked enquiry and an occupancy record for the same "
                "tenant and vacancy before period end, divided by all "
                "exposures in the period."
            )
        numerator = self._count(
            select(func.count(func.distinct(exposures.c.exposure_id)))
            .select_from(exposures)
            .where(converted),
        )
        return self._conversion(numerator, denominator, definition)

    def _notification_metrics(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> NotificationAnalytics:
        generated = self._count(
            select(func.count(RentalInterestNotification.notification_id))
            .where(
                RentalInterestNotification.created_at >= start_at,
                RentalInterestNotification.created_at < end_at,
            ),
        )
        processed = self._count(
            select(
                func.count(func.distinct(
                    NotificationDeliveryAttempt.notification_id,
                )),
            )
            .where(
                NotificationDeliveryAttempt.attempted_at >= start_at,
                NotificationDeliveryAttempt.attempted_at < end_at,
            ),
        )
        retry_rows = self._db.execute(
            select(
                func.count(func.distinct(
                    NotificationDeliveryAttempt.notification_id,
                )),
                func.count(func.distinct(
                    case(
                        (
                            NotificationDeliveryAttempt.attempt_number > 1,
                            NotificationDeliveryAttempt.notification_id,
                        ),
                        else_=None,
                    ),
                )),
            )
            .where(
                NotificationDeliveryAttempt.attempted_at >= start_at,
                NotificationDeliveryAttempt.attempted_at < end_at,
            ),
        ).one()
        notification_to_enquiry = self._notification_enquiry_conversion(
            start_at,
            end_at,
        )
        channel_rows = self._channel_metrics(start_at, end_at)
        whatsapp = next(
            (
                channel
                for channel in channel_rows
                if channel.channel == "whatsapp"
            ),
            None,
        )
        retry_denominator = int(retry_rows[0] or 0)
        retry_numerator = int(retry_rows[1] or 0)
        return NotificationAnalytics(
            notifications_generated=generated,
            notifications_processed=processed,
            retry_rate=(
                retry_numerator / retry_denominator
                if retry_denominator
                else None
            ),
            provider_confirmed_whatsapp_deliveries=(
                whatsapp.provider_confirmed_deliveries or 0
                if whatsapp is not None
                else 0
            ),
            provider_confirmed_whatsapp_delivery_rate=(
                whatsapp.provider_confirmed_delivery_rate
                if whatsapp is not None
                else None
            ),
            notification_to_vacancy_view=self._unavailable_conversion(
                (
                    "Notifications followed by a persisted vacancy-detail "
                    "view, divided by vacancy-linked notifications."
                ),
                (
                    "No notification-click or vacancy-detail-view event is "
                    "stored. In-app read receipts are not vacancy views."
                ),
            ),
            notification_to_enquiry=notification_to_enquiry,
            duplicate_prevention_enforced=True,
            duplicate_prevention_mechanism=(
                "Unique outbox event keys and unique recipient/event keys "
                "on generated notifications."
            ),
            duplicate_suppressions_observed=None,
            duplicate_suppression_count_available=False,
            channels=channel_rows,
        )

    def _channel_metrics(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> list[NotificationChannelAnalytics]:
        processing_seconds = self._elapsed_seconds(
            NotificationDeliveryAttempt.attempted_at,
            RentalInterestNotification.created_at,
        )
        provider_seconds = self._elapsed_seconds(
            NotificationDeliveryAttempt.provider_status_at,
            NotificationDeliveryAttempt.attempted_at,
        )
        rows = self._db.execute(
            select(
                NotificationDeliveryAttempt.channel,
                func.count(NotificationDeliveryAttempt.delivery_attempt_id),
                func.sum(
                    case(
                        (NotificationDeliveryAttempt.outcome == "success", 1),
                        else_=0,
                    ),
                ),
                func.sum(
                    case(
                        (NotificationDeliveryAttempt.outcome == "failed", 1),
                        else_=0,
                    ),
                ),
                func.sum(
                    case(
                        (NotificationDeliveryAttempt.outcome == "pending", 1),
                        else_=0,
                    ),
                ),
                func.count(func.distinct(
                    NotificationDeliveryAttempt.notification_id,
                )),
                func.count(func.distinct(
                    case(
                        (
                            NotificationDeliveryAttempt.attempt_number > 1,
                            NotificationDeliveryAttempt.notification_id,
                        ),
                        else_=None,
                    ),
                )),
                func.sum(
                    case(
                        (
                            and_(
                                NotificationDeliveryAttempt.channel
                                == "whatsapp",
                                NotificationDeliveryAttempt.provider_status
                                .in_(("delivered", "read")),
                            ),
                            1,
                        ),
                        else_=0,
                    ),
                ),
                func.sum(
                    case(
                        (
                            and_(
                                NotificationDeliveryAttempt.channel
                                == "whatsapp",
                                NotificationDeliveryAttempt.provider_status
                                == "read",
                            ),
                            1,
                        ),
                        else_=0,
                    ),
                ),
                func.avg(
                    case(
                        (
                            processing_seconds >= 0,
                            processing_seconds,
                        ),
                        else_=None,
                    ),
                ),
                func.avg(
                    case(
                        (
                            and_(
                                NotificationDeliveryAttempt.channel
                                == "whatsapp",
                                NotificationDeliveryAttempt.provider_status
                                .in_(("delivered", "read")),
                                NotificationDeliveryAttempt.provider_status_at
                                >= NotificationDeliveryAttempt.attempted_at,
                            ),
                            provider_seconds,
                        ),
                        else_=None,
                    ),
                ),
            )
            .select_from(
                NotificationDeliveryAttempt.__table__.join(
                    RentalInterestNotification,
                    RentalInterestNotification.notification_id
                    == NotificationDeliveryAttempt.notification_id,
                ),
            )
            .where(
                NotificationDeliveryAttempt.attempted_at >= start_at,
                NotificationDeliveryAttempt.attempted_at < end_at,
            )
            .group_by(NotificationDeliveryAttempt.channel),
        )
        results: list[NotificationChannelAnalytics] = []
        for row in rows:
            channel = str(row[0])
            attempt_count = int(row[1] or 0)
            succeeded = int(row[2] or 0)
            failed = int(row[3] or 0)
            pending = int(row[4] or 0)
            unique_notifications = int(row[5] or 0)
            retrying_notifications = int(row[6] or 0)
            is_whatsapp = channel == "whatsapp"
            provider_delivered = (
                int(row[7] or 0) if is_whatsapp else None
            )
            results.append(
                NotificationChannelAnalytics(
                    channel=channel,
                    attempts=attempt_count,
                    notifications_attempted=unique_notifications,
                    succeeded=succeeded,
                    failed=failed,
                    pending=pending,
                    retrying_notifications=retrying_notifications,
                    retry_rate=(
                        retrying_notifications / unique_notifications
                        if unique_notifications
                        else None
                    ),
                    accepted_rate=(
                        succeeded / attempt_count if attempt_count else None
                    ),
                    failed_rate=(
                        failed / attempt_count if attempt_count else None
                    ),
                    provider_confirmed_deliveries=provider_delivered,
                    provider_confirmed_delivery_rate=(
                        provider_delivered / attempt_count
                        if provider_delivered is not None and attempt_count
                        else None
                    ),
                    provider_read_receipts=(
                        int(row[8] or 0) if is_whatsapp else None
                    ),
                    average_processing_latency_seconds=(
                        float(row[9]) if row[9] is not None else None
                    ),
                    average_provider_delivery_latency_seconds=(
                        float(row[10])
                        if is_whatsapp and row[10] is not None
                        else None
                    ),
                ),
            )
        return results

    def _notification_enquiry_conversion(
        self,
        start_at: datetime,
        end_at: datetime,
    ) -> AnalyticsConversion:
        tenant_role = (
            select(UserRole.user_id)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(Role.name == "tenant")
        )
        cohort = (
            select(
                RentalInterestNotification.notification_id,
                RentalInterestNotification.recipient_user_id,
                RentalInterestNotification.vacancy_id,
                RentalInterestNotification.created_at,
            )
            .where(
                RentalInterestNotification.created_at >= start_at,
                RentalInterestNotification.created_at < end_at,
                RentalInterestNotification.vacancy_id.is_not(None),
                RentalInterestNotification.recipient_user_id.in_(tenant_role),
            )
            .subquery()
        )
        denominator = self._count(
            select(func.count()).select_from(cohort),
        )
        enquiry_exists = (
            select(ContactRequest.request_id)
            .where(
                ContactRequest.tenant_id == cohort.c.recipient_user_id,
                ContactRequest.vacancy_id == cohort.c.vacancy_id,
                ContactRequest.requested_at >= cohort.c.created_at,
                ContactRequest.requested_at < end_at,
            )
            .correlate(cohort)
            .exists()
        )
        numerator = self._count(
            select(func.count(func.distinct(cohort.c.notification_id)))
            .select_from(cohort)
            .where(enquiry_exists),
        )
        return self._conversion(
            numerator,
            denominator,
            (
                "Vacancy-linked notifications generated in the selected "
                "period followed by a same-recipient, same-vacancy enquiry "
                "before period end, divided by vacancy-linked notifications. "
                "This is temporal association, not proof the notification "
                "caused the enquiry or was delivered/read."
            ),
            limitation=(
                "The conversion is based on generated notifications, not "
                "provider-confirmed delivery."
            ),
        )

    @staticmethod
    def _conversion(
        numerator: int,
        denominator: int,
        definition: str,
        *,
        limitation: str | None = None,
    ) -> AnalyticsConversion:
        return AnalyticsConversion(
            numerator=numerator,
            denominator=denominator,
            rate=numerator / denominator if denominator else None,
            available=True,
            definition=definition,
            limitation=limitation,
        )

    @staticmethod
    def _unavailable_conversion(
        definition: str,
        limitation: str,
    ) -> AnalyticsConversion:
        return AnalyticsConversion(
            numerator=None,
            denominator=None,
            rate=None,
            available=False,
            definition=definition,
            limitation=limitation,
        )

    def _elapsed_seconds(self, later: Any, earlier: Any) -> Any:
        if self._db.get_bind().dialect.name == "sqlite":
            return (func.julianday(later) - func.julianday(earlier)) * 86400
        return func.extract("epoch", later - earlier)

    def _count(self, statement: Any) -> int:
        return int(self._db.scalar(statement) or 0)
