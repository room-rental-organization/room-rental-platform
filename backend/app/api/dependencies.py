from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.admin_permissions import ADMIN_PERMISSIONS
from app.core.security import decode_access_claims
from app.db.session import get_db
from app.models.admin_permission import AdminPermissionGrant
from app.models.user import User
from app.repositories.role_repository import RoleRepository
from app.repositories.user_repository import UserRepository


_bearer_scheme = HTTPBearer(auto_error=False)
_allowed_roles = frozenset({"tenant", "landlord", "admin"})


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(_bearer_scheme),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = decode_access_claims(credentials.credentials)
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = UserRepository(db).get_by_id(claims[0])
    if (user is None or (user.auth_version or 0) != claims[1]
            or (user.email_verification_required and user.email_verified_at is None)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.is_suspended:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is currently restricted.",
        )

    return user


def require_role(required_role: str) -> Callable[..., User]:
    if required_role not in _allowed_roles:
        raise ValueError(f"Unsupported role: {required_role}")

    def role_dependency(
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> User:
        user_roles = RoleRepository(db).list_for_user(current_user.user_id)
        if not any(role.name == required_role for role in user_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return role_dependency


def require_any_role(*required_roles: str) -> Callable[..., User]:
    if not required_roles or any(role not in _allowed_roles for role in required_roles):
        raise ValueError("At least one supported role is required.")

    def role_dependency(
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db)],
    ) -> User:
        user_roles = RoleRepository(db).list_for_user(current_user.user_id)
        if not any(role.name in required_roles for role in user_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user

    return role_dependency


def require_admin_permission(permission: str) -> Callable[..., User]:
    if permission not in ADMIN_PERMISSIONS:
        raise ValueError(f"Unsupported administrator permission: {permission}")

    admin_dependency = require_role("admin")

    def permission_dependency(
        current_admin: Annotated[User, Depends(admin_dependency)],
        db: Annotated[Session, Depends(get_db)],
    ) -> User:
        grant_id = db.scalar(
            select(AdminPermissionGrant.grant_id).where(
                AdminPermissionGrant.user_id == current_admin.user_id,
                AdminPermissionGrant.permission == permission,
            ),
        )
        if grant_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_admin

    return permission_dependency
