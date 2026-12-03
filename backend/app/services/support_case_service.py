from datetime import datetime, timedelta, timezone

from sqlalchemy import cast, or_, select, String, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.role import Role
from app.models.support_case import SupportCase, SupportCaseHistory
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.support import (
    AdminSupportCaseResponse,
    SupportCaseCreateRequest,
    SupportCaseHistoryResponse,
    SupportCaseResponse,
    SupportCaseUpdateRequest,
)
from app.services.security_audit_service import (
    actor_role_for_user,
    record_security_audit,
)


class SupportCaseNotFoundError(Exception):
    pass


class SupportCaseForbiddenError(Exception):
    pass


class SupportCaseStateError(Exception):
    pass


class SupportCaseRateLimitError(Exception):
    pass


class SupportCaseService:
    TRANSITIONS = {
        "open": {"in_progress", "waiting_on_user", "resolved", "closed"},
        "in_progress": {"open", "waiting_on_user", "resolved", "closed"},
        "waiting_on_user": {"open", "in_progress", "resolved", "closed"},
        "resolved": {"open", "in_progress", "closed"},
        "closed": {"open"},
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        requester_user_id: int,
        request: SupportCaseCreateRequest,
    ) -> SupportCaseResponse:
        daily_limit = get_settings().support_max_submissions_per_day
        submissions_today = self._db.scalar(
            select(func.count(SupportCase.case_id)).where(
                SupportCase.requester_user_id == requester_user_id,
                SupportCase.created_at
                >= datetime.now(timezone.utc) - timedelta(days=1),
            ),
        ) or 0
        if submissions_today >= daily_limit:
            raise SupportCaseRateLimitError(
                "The daily support request limit has been reached.",
            )

        case = SupportCase(
            requester_user_id=requester_user_id,
            category=request.category,
            subject=request.subject.strip(),
            details=request.details.strip(),
        )
        try:
            self._db.add(case)
            self._db.flush()
            self._add_history(
                case.case_id,
                requester_user_id,
                "created",
            )
            record_security_audit(
                self._db,
                actor_user_id=requester_user_id,
                actor_role=actor_role_for_user(self._db, requester_user_id),
                action_type="support_case.created",
                resource_type="support_case",
                resource_id=case.case_id,
                reason="Support case submitted.",
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return SupportCaseResponse.model_validate(case)

    def list_for_user(
        self,
        requester_user_id: int,
        *,
        limit: int,
        offset: int,
    ) -> list[SupportCaseResponse]:
        cases = self._db.scalars(
            select(SupportCase)
            .where(SupportCase.requester_user_id == requester_user_id)
            .order_by(SupportCase.created_at.desc(), SupportCase.case_id.desc())
            .limit(limit)
            .offset(offset),
        ).all()
        return [SupportCaseResponse.model_validate(case) for case in cases]

    def get_for_user(
        self,
        case_id: int,
        requester_user_id: int,
    ) -> SupportCaseResponse:
        case = self._db.scalar(
            select(SupportCase).where(
                SupportCase.case_id == case_id,
                SupportCase.requester_user_id == requester_user_id,
            ),
        )
        if case is None:
            raise SupportCaseNotFoundError("Support case not found.")
        return SupportCaseResponse.model_validate(case)

    def list_for_admin(
        self,
        *,
        status_filter: str | None,
        category_filter: str | None,
        priority_filter: str | None,
        query: str | None,
        limit: int,
        offset: int,
    ) -> list[AdminSupportCaseResponse]:
        statement = select(SupportCase)
        if status_filter is not None:
            statement = statement.where(SupportCase.status == status_filter)
        if category_filter is not None:
            statement = statement.where(SupportCase.category == category_filter)
        if priority_filter is not None:
            statement = statement.where(SupportCase.priority == priority_filter)
        if query is not None:
            normalized = query.strip()
            statement = statement.where(
                or_(
                    SupportCase.subject.ilike(f"%{normalized}%"),
                    cast(SupportCase.case_id, String).ilike(f"%{normalized}%"),
                    cast(SupportCase.requester_user_id, String).ilike(
                        f"%{normalized}%",
                    ),
                ),
            )
        cases = self._db.scalars(
            statement.order_by(
                SupportCase.created_at.desc(),
                SupportCase.case_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AdminSupportCaseResponse.model_validate(case)
            for case in cases
        ]

    def get_for_admin(self, case_id: int) -> AdminSupportCaseResponse:
        case = self._get_case(case_id)
        return AdminSupportCaseResponse.model_validate(case)

    def get_history(
        self,
        case_id: int,
    ) -> list[SupportCaseHistoryResponse]:
        self._get_case(case_id)
        history = self._db.scalars(
            select(SupportCaseHistory)
            .where(SupportCaseHistory.case_id == case_id)
            .order_by(
                SupportCaseHistory.created_at,
                SupportCaseHistory.history_id,
            ),
        ).all()
        return [
            SupportCaseHistoryResponse.model_validate(entry)
            for entry in history
        ]

    def add_internal_note(
        self,
        case_id: int,
        actor_user_id: int,
        note: str,
    ) -> list[SupportCaseHistoryResponse]:
        normalized_note = self._internal_note(note)
        if normalized_note is None:
            raise SupportCaseStateError("An internal note is required.")
        self._get_case(case_id, for_update=True)
        try:
            self._add_history(
                case_id,
                actor_user_id,
                "note_added",
                normalized_note,
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role="admin",
                action_type="support_case.note_added",
                resource_type="support_case",
                resource_id=case_id,
                reason="Internal support investigation note added.",
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return self.get_history(case_id)

    def assign(
        self,
        case_id: int,
        actor_user_id: int,
        assigned_admin_user_id: int | None,
        note: str | None,
    ) -> AdminSupportCaseResponse:
        case = self._get_case(case_id, for_update=True)
        if assigned_admin_user_id is not None:
            is_admin = self._db.scalar(
                select(User.user_id)
                .join(UserRole, UserRole.user_id == User.user_id)
                .join(Role, Role.role_id == UserRole.role_id)
                .where(
                    User.user_id == assigned_admin_user_id,
                    Role.name == "admin",
                    User.is_suspended.is_(False),
                ),
            )
            if is_admin is None:
                raise SupportCaseForbiddenError(
                    "Cases can only be assigned to active administrators.",
                )
        if case.assigned_admin_user_id == assigned_admin_user_id:
            raise SupportCaseStateError("The case already has that owner.")

        case.assigned_admin_user_id = assigned_admin_user_id
        case.assigned_at = (
            datetime.now(timezone.utc)
            if assigned_admin_user_id is not None
            else None
        )
        case.updated_at = datetime.now(timezone.utc)
        try:
            self._add_history(
                case_id,
                actor_user_id,
                "assigned",
                self._internal_note(note),
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role="admin",
                action_type="support_case.assigned",
                resource_type="support_case",
                resource_id=case_id,
                reason="Support case assignment changed.",
                monitor_abuse=True,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return AdminSupportCaseResponse.model_validate(case)

    def update(
        self,
        case_id: int,
        actor_user_id: int,
        request: SupportCaseUpdateRequest,
    ) -> AdminSupportCaseResponse:
        case = self._get_case(case_id, for_update=True)
        now = datetime.now(timezone.utc)
        normalized_note = self._internal_note(request.note)
        if (
            (request.status is None or request.status == case.status)
            and (request.priority is None or request.priority == case.priority)
        ):
            raise SupportCaseStateError("The case already has those values.")
        try:
            if request.status is not None and request.status != case.status:
                if request.status not in self.TRANSITIONS[case.status]:
                    raise SupportCaseStateError(
                        f"A case cannot move from {case.status} to {request.status}.",
                    )
                if request.status in {"resolved", "closed"} and not normalized_note:
                    raise SupportCaseStateError(
                        "A resolution note is required to resolve or close a case.",
                    )
                previous_status = case.status
                case.status = request.status
                if request.status in {"resolved", "closed"}:
                    case.resolution_note = normalized_note
                    case.resolved_at = now
                elif previous_status in {"resolved", "closed"}:
                    case.resolution_note = None
                    case.resolved_at = None
                    case.closed_at = None
                case.closed_at = now if request.status == "closed" else None
                self._add_history(
                    case_id,
                    actor_user_id,
                    "status_changed",
                    f"{previous_status} -> {request.status}: {normalized_note or 'Status updated.'}",
                )
                record_security_audit(
                    self._db,
                    actor_user_id=actor_user_id,
                    actor_role="admin",
                    action_type="support_case.status_changed",
                    resource_type="support_case",
                    resource_id=case_id,
                    reason="Support case decision recorded.",
                    monitor_abuse=True,
                )
            if request.priority is not None and request.priority != case.priority:
                previous_priority = case.priority
                case.priority = request.priority
                self._add_history(
                    case_id,
                    actor_user_id,
                    "priority_changed",
                    f"{previous_priority} -> {request.priority}: {normalized_note or 'Priority updated.'}",
                )
                record_security_audit(
                    self._db,
                    actor_user_id=actor_user_id,
                    actor_role="admin",
                    action_type="support_case.priority_changed",
                    resource_type="support_case",
                    resource_id=case_id,
                    reason="Support case priority changed.",
                    monitor_abuse=True,
                )
            case.updated_at = now
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return AdminSupportCaseResponse.model_validate(case)

    def _get_case(
        self,
        case_id: int,
        *,
        for_update: bool = False,
    ) -> SupportCase:
        statement = select(SupportCase).where(SupportCase.case_id == case_id)
        if for_update:
            statement = statement.with_for_update()
        case = self._db.scalar(statement)
        if case is None:
            raise SupportCaseNotFoundError("Support case not found.")
        return case

    def _add_history(
        self,
        case_id: int,
        actor_user_id: int,
        action: str,
        note: str | None = None,
    ) -> None:
        self._db.add(
            SupportCaseHistory(
                case_id=case_id,
                actor_user_id=actor_user_id,
                action=action,
                note=note,
            ),
        )

    @staticmethod
    def _internal_note(note: str | None) -> str | None:
        if note is None:
            return None
        normalized = note.strip()
        return normalized or None
