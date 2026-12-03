from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.user import User
from app.schemas.user import UserProfileUpdate
from app.services.security_audit_service import (
    actor_role_for_user,
    record_security_audit,
)


class UserService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def update_profile(
        self,
        user: User,
        changes: UserProfileUpdate,
    ) -> User:
        changed_fields = [
            field_name
            for field_name, value in changes.model_dump(
                exclude_unset=True,
            ).items()
            if getattr(user, field_name) != value
        ]
        for field_name, value in changes.model_dump(exclude_unset=True).items():
            setattr(user, field_name, value)

        try:
            if changed_fields:
                record_security_audit(
                    self._db,
                    actor_user_id=user.user_id,
                    actor_role=actor_role_for_user(self._db, user.user_id),
                    action_type="account.profile_updated",
                    resource_type="user",
                    resource_id=user.user_id,
                    reason=f"Updated profile fields: {', '.join(changed_fields)}.",
                )
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return user
