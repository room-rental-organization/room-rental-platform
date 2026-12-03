from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import cast, func, or_, select, String
from sqlalchemy.orm import Session

from app.models.account_moderation import (
    AccountModerationHistory,
    AdminRoleAssignmentHistory,
)
from app.models.abuse_indicator import AbuseIndicator, AbuseIndicatorHistory
from app.models.admin_permission import AdminPermissionHistory
from app.models.lead import Lead, LeadDisputeHistory
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.report import Report, ReportHistory
from app.models.role import Role
from app.models.support_case import SupportCase, SupportCaseHistory
from app.models.trust_verification import TrustVerificationHistory
from app.models.trust_verification import TrustVerificationRequest
from app.models.user import User
from app.models.user_role import UserRole
from app.models.vacancy import Vacancy, VacancyLifecycleEvent
from app.schemas.admin_operations import (
    AdminActivityResponse,
    AdminOperationsOverviewResponse,
    AdminUserResponse,
    AdminVacancyResponse,
)


class AdminOperationsService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def overview(
        self,
        *,
        now: datetime | None = None,
    ) -> AdminOperationsOverviewResponse:
        current_time = now or self._now()
        vacancy_counts = self._count_by_status(Vacancy.status, Vacancy)
        vacancy_alert_counts = self._db.execute(
            select(
                select(func.count(Vacancy.vacancy_id))
                .where(
                    Vacancy.status == "open",
                    Vacancy.expires_at.is_not(None),
                    Vacancy.expires_at <= current_time,
                )
                .scalar_subquery(),
                select(func.count(Vacancy.vacancy_id))
                .where(
                    Vacancy.status == "upcoming",
                    Vacancy.availability_date < current_time.date(),
                )
                .scalar_subquery(),
            ),
        ).one()
        role_counts = self._role_user_counts()
        moderated_listings = (
            select(ListingModeration.listing_id)
            .group_by(ListingModeration.listing_id)
            .subquery()
        )
        return AdminOperationsOverviewResponse(
            as_of=current_time,
            registered_tenants=role_counts.get("tenant", 0),
            registered_landlords=role_counts.get("landlord", 0),
            active_accounts=self._count(
                select(func.count(User.user_id)).where(
                    User.is_suspended.is_(False),
                ),
            ),
            restricted_accounts=self._count(
                select(func.count(User.user_id)).where(
                    User.is_suspended.is_(True),
                ),
            ),
            open_vacancies=vacancy_counts.get("open", 0),
            open_vacancies_past_expiration=int(vacancy_alert_counts[0] or 0),
            upcoming_vacancies_past_availability_date=int(
                vacancy_alert_counts[1] or 0,
            ),
            moderated_listings=self._count(
                select(func.count()).select_from(moderated_listings),
            ),
            pending_verifications=self._count(
                select(func.count(TrustVerificationRequest.request_id)).where(
                    TrustVerificationRequest.status == "pending",
                ),
            ),
            outstanding_reports=self._count(
                select(func.count(Report.report_id)).where(
                    Report.status.in_(("open", "under_review")),
                ),
            ),
            open_disputes=self._count(
                select(func.count(Lead.lead_id)).where(
                    Lead.dispute_status == "open",
                ),
            ),
            open_support_cases=self._count(
                select(func.count(SupportCase.case_id)).where(
                    SupportCase.status.in_(
                        ("open", "in_progress", "waiting_on_user"),
                    ),
                ),
            ),
            open_abuse_indicators=self._count(
                select(func.count(AbuseIndicator.indicator_id)).where(
                    AbuseIndicator.status.in_(("open", "investigating")),
                ),
            ),
            subscriptions={
                "available": False,
                "message": "Subscription records are not tracked by this platform.",
            },
            payments={
                "available": False,
                "message": "Payment and transaction records are not tracked by this platform.",
            },
            support={"available": True},
            recent_activity=self._recent_activity(),
        )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def list_users(
        self,
        *,
        query: str | None,
        role: str | None,
        restricted: bool | None,
        limit: int,
        offset: int,
    ) -> list[AdminUserResponse]:
        statement = select(User)
        if query:
            normalized = query.strip()
            statement = statement.where(
                or_(
                    User.full_name.ilike(f"%{normalized}%"),
                    cast(User.user_id, String).ilike(f"%{normalized}%"),
                ),
            )
        if role:
            role_exists = (
                select(UserRole.user_id)
                .join(Role, Role.role_id == UserRole.role_id)
                .where(
                    UserRole.user_id == User.user_id,
                    Role.name == role,
                )
                .exists()
            )
            statement = statement.where(role_exists)
        if restricted is not None:
            statement = statement.where(User.is_suspended.is_(restricted))
        users = list(
            self._db.scalars(
                statement.order_by(User.created_at.desc(), User.user_id.desc())
                .limit(limit)
                .offset(offset),
            ).all(),
        )
        if not users:
            return []
        user_ids = [user.user_id for user in users]
        role_rows = self._db.execute(
            select(UserRole.user_id, Role.name)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(UserRole.user_id.in_(user_ids))
            .order_by(Role.name),
        ).all()
        roles_by_user: dict[int, list[str]] = defaultdict(list)
        for user_id, role_name in role_rows:
            roles_by_user[user_id].append(role_name)
        return [
            AdminUserResponse(
                user_id=user.user_id,
                full_name=user.full_name,
                roles=roles_by_user[user.user_id],
                is_suspended=user.is_suspended,
                created_at=user.created_at,
            )
            for user in users
        ]

    def list_vacancies(
        self,
        *,
        query: str | None,
        vacancy_status: str | None,
        limit: int,
        offset: int,
    ) -> list[AdminVacancyResponse]:
        statement = (
            select(Vacancy, Listing, User)
            .join(Listing, Listing.listing_id == Vacancy.listing_id)
            .join(User, User.user_id == Listing.landlord_id)
        )
        if query:
            normalized = query.strip()
            statement = statement.where(
                or_(
                    Listing.title.ilike(f"%{normalized}%"),
                    Listing.address.ilike(f"%{normalized}%"),
                    User.full_name.ilike(f"%{normalized}%"),
                    cast(Vacancy.vacancy_id, String).ilike(f"%{normalized}%"),
                    cast(Listing.listing_id, String).ilike(f"%{normalized}%"),
                ),
            )
        if vacancy_status:
            statement = statement.where(Vacancy.status == vacancy_status)
        rows = self._db.execute(
            statement.order_by(
                Vacancy.updated_at.desc(),
                Vacancy.vacancy_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AdminVacancyResponse(
                vacancy_id=vacancy.vacancy_id,
                listing_id=listing.listing_id,
                listing_title=listing.title,
                listing_address=listing.address,
                landlord_user_id=landlord.user_id,
                landlord_name=landlord.full_name,
                availability_date=vacancy.availability_date,
                monthly_rent=vacancy.monthly_rent,
                status=vacancy.status,
                expires_at=vacancy.expires_at,
                completed_at=vacancy.completed_at,
                created_at=vacancy.created_at,
                updated_at=vacancy.updated_at,
            )
            for vacancy, listing, landlord in rows
        ]

    def _count(self, statement: Any) -> int:
        return int(self._db.scalar(statement) or 0)

    def _count_by_status(self, column: Any, model: Any) -> dict[str, int]:
        rows = self._db.execute(
            select(column, func.count()).select_from(model).group_by(column),
        ).all()
        return {str(status): int(count) for status, count in rows}

    def _role_user_counts(self) -> dict[str, int]:
        rows = self._db.execute(
            select(Role.name, func.count(func.distinct(UserRole.user_id)))
            .join(UserRole, UserRole.role_id == Role.role_id)
            .where(Role.name.in_(("tenant", "landlord")))
            .group_by(Role.name),
        ).all()
        return {role_name: int(count) for role_name, count in rows}

    def _recent_activity(self) -> list[AdminActivityResponse]:
        activity_rows: list[tuple[str, int, str, int | None, Any]] = []
        sources = (
            (
                "account_moderation",
                select(
                    AccountModerationHistory.target_user_id,
                    AccountModerationHistory.action,
                    AccountModerationHistory.actor_user_id,
                    AccountModerationHistory.created_at,
                )
                .order_by(AccountModerationHistory.created_at.desc())
                .limit(15),
            ),
            (
                "listing_moderation",
                select(
                    ListingModeration.listing_id,
                    ListingModeration.decision,
                    ListingModeration.admin_id,
                    ListingModeration.decided_at,
                )
                .order_by(ListingModeration.decided_at.desc())
                .limit(15),
            ),
            (
                "report",
                select(
                    ReportHistory.report_id,
                    ReportHistory.action,
                    ReportHistory.actor_user_id,
                    ReportHistory.created_at,
                )
                .where(ReportHistory.action != "submitted")
                .order_by(ReportHistory.created_at.desc())
                .limit(15),
            ),
            (
                "lead_dispute",
                select(
                    LeadDisputeHistory.lead_id,
                    LeadDisputeHistory.action,
                    LeadDisputeHistory.actor_user_id,
                    LeadDisputeHistory.created_at,
                )
                .where(LeadDisputeHistory.action.in_(("resolved", "dismissed")))
                .order_by(LeadDisputeHistory.created_at.desc())
                .limit(15),
            ),
            (
                "verification",
                select(
                    TrustVerificationHistory.request_id,
                    TrustVerificationHistory.action,
                    TrustVerificationHistory.actor_user_id,
                    TrustVerificationHistory.created_at,
                )
                .where(
                    TrustVerificationHistory.action.in_(
                        (
                            "approved",
                            "rejected",
                            "information_requested",
                            "evidence_accessed",
                        ),
                    ),
                )
                .order_by(TrustVerificationHistory.created_at.desc())
                .limit(15),
            ),
            (
                "admin_permission",
                select(
                    AdminPermissionHistory.target_user_id,
                    AdminPermissionHistory.action,
                    AdminPermissionHistory.actor_user_id,
                    AdminPermissionHistory.created_at,
                )
                .where(AdminPermissionHistory.actor_type == "user")
                .order_by(AdminPermissionHistory.created_at.desc())
                .limit(15),
            ),
            (
                "role_assignment",
                select(
                    AdminRoleAssignmentHistory.target_user_id,
                    AdminRoleAssignmentHistory.action,
                    AdminRoleAssignmentHistory.actor_user_id,
                    AdminRoleAssignmentHistory.created_at,
                )
                .order_by(AdminRoleAssignmentHistory.created_at.desc())
                .limit(15),
            ),
            (
                "support_case",
                select(
                    SupportCaseHistory.case_id,
                    SupportCaseHistory.action,
                    SupportCaseHistory.actor_user_id,
                    SupportCaseHistory.created_at,
                )
                .where(SupportCaseHistory.action != "created")
                .order_by(SupportCaseHistory.created_at.desc())
                .limit(15),
            ),
            (
                "abuse_indicator",
                select(
                    AbuseIndicatorHistory.indicator_id,
                    AbuseIndicatorHistory.action,
                    AbuseIndicatorHistory.actor_user_id,
                    AbuseIndicatorHistory.created_at,
                )
                .order_by(AbuseIndicatorHistory.created_at.desc())
                .limit(15),
            ),
        )
        for event_type, statement in sources:
            for target_id, action, actor_id, created_at in self._db.execute(
                statement,
            ).all():
                activity_rows.append(
                    (
                        event_type,
                        target_id,
                        action,
                        actor_id,
                        created_at,
                    ),
                )

        vacancy_events = (
            select(
                VacancyLifecycleEvent.vacancy_id,
                VacancyLifecycleEvent.event_type,
                VacancyLifecycleEvent.actor_user_id,
                VacancyLifecycleEvent.occurred_at,
            )
            .join(UserRole, UserRole.user_id == VacancyLifecycleEvent.actor_user_id)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(
                Role.name == "admin",
                VacancyLifecycleEvent.actor_type == "user",
            )
            .order_by(VacancyLifecycleEvent.occurred_at.desc())
            .limit(15)
        )
        for target_id, action, actor_id, created_at in self._db.execute(
            vacancy_events,
        ).all():
            activity_rows.append(
                ("vacancy", target_id, action, actor_id, created_at),
            )

        activity_rows.sort(
            key=lambda row: (
                row[4].replace(tzinfo=None) if row[4].tzinfo else row[4],
            ),
            reverse=True,
        )
        return [
            AdminActivityResponse(
                event_type=event_type,
                target_id=target_id,
                action=action,
                actor_user_id=actor_id,
                created_at=created_at,
            )
            for event_type, target_id, action, actor_id, created_at in activity_rows[:20]
        ]
