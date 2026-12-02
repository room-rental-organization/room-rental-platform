from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account_moderation import AccountModerationHistory
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository
from app.schemas.account_moderation import (
    AccountModerationHistoryResponse,
    AccountModerationResponse,
)
from app.services.security_audit_service import record_security_audit


class AccountModerationError(Exception):
    pass


class AccountModerationNotFoundError(AccountModerationError):
    pass


class AccountModerationStateError(AccountModerationError):
    pass


class AccountModerationService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._users = UserRepository(db)
        self._roles = RoleRepository(db)

    def restrict(
        self,
        user_id: int,
        admin_id: int,
        reason: str,
    ) -> AccountModerationResponse:
        return self._set_restriction(user_id, admin_id, reason, True)

    def restore(
        self,
        user_id: int,
        admin_id: int,
        reason: str,
    ) -> AccountModerationResponse:
        return self._set_restriction(user_id, admin_id, reason, False)

    def history_for_user(
        self,
        user_id: int,
    ) -> list[AccountModerationHistoryResponse]:
        if self._users.get_by_id(user_id) is None:
            raise AccountModerationNotFoundError("Account does not exist.")
        history = self._db.scalars(
            select(AccountModerationHistory)
            .where(AccountModerationHistory.target_user_id == user_id)
            .order_by(
                AccountModerationHistory.created_at,
                AccountModerationHistory.history_id,
            ),
        ).all()
        return [
            AccountModerationHistoryResponse.model_validate(entry)
            for entry in history
        ]

    def _set_restriction(
        self,
        user_id: int,
        admin_id: int,
        reason: str,
        restricted: bool,
    ) -> AccountModerationResponse:
        if user_id == admin_id:
            raise AccountModerationStateError(
                "Administrators cannot restrict or restore their own account.",
            )
        user = self._users.get_by_id(user_id)
        if user is None:
            raise AccountModerationNotFoundError("Account does not exist.")
        if any(role.name == "admin" for role in self._roles.list_for_user(user_id)):
            raise AccountModerationStateError(
                "Administrator accounts cannot be restricted through this action.",
            )
        if user.is_suspended == restricted:
            state = "already restricted" if restricted else "not restricted"
            raise AccountModerationStateError(f"The account is {state}.")
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise AccountModerationStateError(
                "A reason is required for account moderation.",
            )

        action = "restricted" if restricted else "restored"
        user.is_suspended = restricted
        history = AccountModerationHistory(
            target_user_id=user_id,
            actor_user_id=admin_id,
            action=action,
            reason=normalized_reason,
            created_at=datetime.now(timezone.utc),
        )
        self._db.add(history)
        record_security_audit(
            self._db,
            actor_user_id=admin_id,
            actor_role="admin",
            action_type=f"account.{action}",
            resource_type="user",
            resource_id=user_id,
            reason="Account moderation reason is retained in moderation history.",
            monitor_abuse=True,
        )
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return AccountModerationResponse(
            user_id=user.user_id,
            is_suspended=user.is_suspended,
            action=action,
            reason=normalized_reason,
            actor_user_id=admin_id,
            created_at=history.created_at,
        )
