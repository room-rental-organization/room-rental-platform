from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.admin_permissions import ADMIN_PERMISSIONS
from app.models.admin_permission import (
    AdminPermissionGrant,
    AdminPermissionHistory,
)
from app.models.role import Role
from app.models.user_role import UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.admin_operations import (
    AdminPermissionHistoryResponse,
    AdminPermissionResponse,
)
from app.services.security_audit_service import record_security_audit


class AdminPermissionError(Exception):
    pass


class AdminPermissionNotFoundError(AdminPermissionError):
    pass


class AdminPermissionStateError(AdminPermissionError):
    pass


class AdminPermissionService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._users = UserRepository(db)

    def list_for_user(self, user_id: int) -> AdminPermissionResponse:
        self._require_admin_account(user_id)
        permissions = list(
            self._db.scalars(
                select(AdminPermissionGrant.permission)
                .where(AdminPermissionGrant.user_id == user_id)
                .order_by(AdminPermissionGrant.permission),
            ).all(),
        )
        return AdminPermissionResponse(
            user_id=user_id,
            permissions=permissions,
        )

    def history_for_user(
        self,
        user_id: int,
    ) -> list[AdminPermissionHistoryResponse]:
        self._require_admin_account(user_id)
        rows = self._db.scalars(
            select(AdminPermissionHistory)
            .where(AdminPermissionHistory.target_user_id == user_id)
            .order_by(
                AdminPermissionHistory.created_at,
                AdminPermissionHistory.history_id,
            ),
        ).all()
        return [
            AdminPermissionHistoryResponse.model_validate(row)
            for row in rows
        ]

    def grant(
        self,
        user_id: int,
        actor_user_id: int,
        permission: str,
        reason: str,
    ) -> AdminPermissionResponse:
        return self._change(
            user_id,
            actor_user_id,
            permission,
            reason,
            "granted",
        )

    def revoke(
        self,
        user_id: int,
        actor_user_id: int,
        permission: str,
        reason: str,
    ) -> AdminPermissionResponse:
        return self._change(
            user_id,
            actor_user_id,
            permission,
            reason,
            "revoked",
        )

    def _change(
        self,
        user_id: int,
        actor_user_id: int,
        permission: str,
        reason: str,
        action: str,
    ) -> AdminPermissionResponse:
        if permission not in ADMIN_PERMISSIONS:
            raise AdminPermissionStateError("Unknown administrator permission.")
        if actor_user_id == user_id:
            raise AdminPermissionStateError(
                "Administrators cannot change their own permissions.",
            )
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise AdminPermissionStateError(
                "A reason is required for administrator permission changes.",
            )
        self._require_admin_account(user_id)

        grant = self._db.scalar(
            select(AdminPermissionGrant)
            .where(
                AdminPermissionGrant.user_id == user_id,
                AdminPermissionGrant.permission == permission,
            )
            .with_for_update(),
        )
        if action == "granted":
            if grant is not None:
                raise AdminPermissionStateError(
                    "The administrator already has this permission.",
                )
            self._db.add(
                AdminPermissionGrant(
                    user_id=user_id,
                    permission=permission,
                    granted_by_user_id=actor_user_id,
                ),
            )
        else:
            if grant is None:
                raise AdminPermissionStateError(
                    "The administrator does not have this permission.",
                )
            self._db.delete(grant)

        self._db.add(
            AdminPermissionHistory(
                target_user_id=user_id,
                actor_user_id=actor_user_id,
                actor_type="user",
                permission=permission,
                action=action,
                reason=normalized_reason,
                created_at=datetime.now(timezone.utc),
            ),
        )
        record_security_audit(
            self._db,
            actor_user_id=actor_user_id,
            actor_role="admin",
            action_type=f"admin_permission.{action}",
            resource_type="user",
            resource_id=user_id,
            reason="Permission change reason is retained in permission history.",
            monitor_abuse=True,
        )
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return self.list_for_user(user_id)

    def _require_admin_account(self, user_id: int) -> None:
        user = self._users.get_by_id(user_id)
        if user is None:
            raise AdminPermissionNotFoundError(
                "Administrator account does not exist.",
            )
        is_admin = self._db.scalar(
            select(UserRole.user_id)
            .join(Role, Role.role_id == UserRole.role_id)
            .where(UserRole.user_id == user_id, Role.name == "admin")
            .limit(1),
        )
        if is_admin is None:
            raise AdminPermissionStateError(
                "Permissions can only be assigned to administrator accounts.",
            )
