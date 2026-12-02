from datetime import datetime, timezone

from sqlalchemy import case, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.abuse_indicator import AbuseIndicator, AbuseIndicatorHistory
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.abuse import (
    AbuseIndicatorHistoryResponse,
    AbuseIndicatorResponse,
    AbuseIndicatorStatus,
)
from app.services.security_audit_service import record_security_audit


class AbuseIndicatorNotFoundError(Exception):
    pass


class AbuseIndicatorForbiddenError(Exception):
    pass


class AbuseIndicatorStateError(Exception):
    pass


class AbuseIndicatorService:
    TERMINAL_STATUSES = {"false_positive", "confirmed", "resolved"}

    def __init__(self, db: Session) -> None:
        self._db = db

    def list_indicators(
        self,
        *,
        status_filter: AbuseIndicatorStatus | None,
        signal_type: str | None,
        priority: str | None,
        subject_type: str | None,
        subject_id: str | None,
        limit: int,
        offset: int,
    ) -> list[AbuseIndicatorResponse]:
        statement = select(AbuseIndicator)
        if status_filter is not None:
            statement = statement.where(AbuseIndicator.status == status_filter)
        if signal_type is not None:
            statement = statement.where(AbuseIndicator.signal_type == signal_type)
        if priority is not None:
            statement = statement.where(AbuseIndicator.priority == priority)
        if subject_type is not None:
            statement = statement.where(
                AbuseIndicator.subject_type == subject_type,
            )
        if subject_id is not None:
            statement = statement.where(AbuseIndicator.subject_id == subject_id)
        indicators = self._db.scalars(
            statement.order_by(
                case(
                    (AbuseIndicator.status == "open", 0),
                    (AbuseIndicator.status == "investigating", 1),
                    else_=2,
                ),
                case(
                    (AbuseIndicator.priority == "urgent", 0),
                    (AbuseIndicator.priority == "high", 1),
                    else_=2,
                ),
                AbuseIndicator.last_detected_at.desc(),
                AbuseIndicator.indicator_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AbuseIndicatorResponse.model_validate(indicator)
            for indicator in indicators
        ]

    def get_indicator(self, indicator_id: int) -> AbuseIndicatorResponse:
        return AbuseIndicatorResponse.model_validate(
            self._get_indicator(indicator_id),
        )

    def get_history(
        self,
        indicator_id: int,
    ) -> list[AbuseIndicatorHistoryResponse]:
        self._get_indicator(indicator_id)
        history = self._db.scalars(
            select(AbuseIndicatorHistory)
            .where(AbuseIndicatorHistory.indicator_id == indicator_id)
            .order_by(
                AbuseIndicatorHistory.created_at,
                AbuseIndicatorHistory.history_id,
            ),
        ).all()
        return [
            AbuseIndicatorHistoryResponse.model_validate(entry)
            for entry in history
        ]

    def assign(
        self,
        indicator_id: int,
        actor_user_id: int,
        assigned_admin_user_id: int | None,
        note: str | None,
    ) -> AbuseIndicatorResponse:
        indicator = self._get_indicator(indicator_id, for_update=True)
        self._require_open(indicator)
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
                raise AbuseIndicatorForbiddenError(
                    "Indicators can only be assigned to active administrators.",
                )
        if indicator.assigned_admin_user_id == assigned_admin_user_id:
            raise AbuseIndicatorStateError(
                "The indicator already has that owner.",
            )

        indicator.assigned_admin_user_id = assigned_admin_user_id
        indicator.updated_at = datetime.now(timezone.utc)
        try:
            self._add_history(
                indicator_id,
                actor_user_id,
                "assigned",
                self._internal_note(note),
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role="admin",
                action_type="abuse_indicator.assigned",
                resource_type="abuse_indicator",
                resource_id=indicator_id,
                reason="Abuse investigation assignment changed.",
                monitor_abuse=True,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return AbuseIndicatorResponse.model_validate(indicator)

    def update_status(
        self,
        indicator_id: int,
        actor_user_id: int,
        status: AbuseIndicatorStatus,
        note: str,
    ) -> AbuseIndicatorResponse:
        indicator = self._get_indicator(indicator_id, for_update=True)
        self._require_open(indicator)
        normalized_note = self._internal_note(note)
        if normalized_note is None:
            raise AbuseIndicatorStateError(
                "A documented investigation outcome is required.",
            )
        if status == "open":
            raise AbuseIndicatorStateError(
                "Indicators can be marked investigating or given an outcome.",
            )
        if status == indicator.status:
            raise AbuseIndicatorStateError(
                "The indicator already has that status.",
            )

        previous_status = indicator.status
        indicator.status = status
        indicator.resolution_note = normalized_note
        indicator.updated_at = datetime.now(timezone.utc)
        if status in self.TERMINAL_STATUSES:
            indicator.resolved_by_user_id = actor_user_id
            indicator.resolved_at = indicator.updated_at
        try:
            self._add_history(
                indicator_id,
                actor_user_id,
                "status_changed",
                f"{previous_status} -> {status}: {normalized_note}",
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role="admin",
                action_type=f"abuse_indicator.{status}",
                resource_type="abuse_indicator",
                resource_id=indicator_id,
                reason="Abuse indicator outcome documented.",
                monitor_abuse=True,
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return AbuseIndicatorResponse.model_validate(indicator)

    def add_note(
        self,
        indicator_id: int,
        actor_user_id: int,
        note: str,
    ) -> list[AbuseIndicatorHistoryResponse]:
        indicator = self._get_indicator(indicator_id, for_update=True)
        self._require_open(indicator)
        normalized_note = self._internal_note(note)
        if normalized_note is None:
            raise AbuseIndicatorStateError("An investigation note is required.")
        try:
            self._add_history(
                indicator_id,
                actor_user_id,
                "note_added",
                normalized_note,
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role="admin",
                action_type="abuse_indicator.note_added",
                resource_type="abuse_indicator",
                resource_id=indicator_id,
                reason="Abuse investigation note added.",
            )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return self.get_history(indicator_id)

    def _get_indicator(
        self,
        indicator_id: int,
        *,
        for_update: bool = False,
    ) -> AbuseIndicator:
        statement = select(AbuseIndicator).where(
            AbuseIndicator.indicator_id == indicator_id,
        )
        if for_update:
            statement = statement.with_for_update()
        indicator = self._db.scalar(statement)
        if indicator is None:
            raise AbuseIndicatorNotFoundError("Abuse indicator not found.")
        return indicator

    @classmethod
    def _require_open(cls, indicator: AbuseIndicator) -> None:
        if indicator.status in cls.TERMINAL_STATUSES:
            raise AbuseIndicatorStateError(
                "A completed investigation cannot be changed.",
            )

    def _add_history(
        self,
        indicator_id: int,
        actor_user_id: int,
        action: str,
        note: str | None = None,
    ) -> None:
        self._db.add(
            AbuseIndicatorHistory(
                indicator_id=indicator_id,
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
