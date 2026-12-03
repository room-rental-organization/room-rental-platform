from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.security_audit import SecurityAuditEvent
from app.schemas.admin_operations import AdminAuditEventResponse


class SecurityAuditQueryService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_events(
        self,
        *,
        actor_user_id: int | None,
        action_type: str | None,
        resource_type: str | None,
        resource_id: str | None,
        limit: int,
        offset: int,
    ) -> list[AdminAuditEventResponse]:
        statement = select(SecurityAuditEvent)
        if actor_user_id is not None:
            statement = statement.where(
                SecurityAuditEvent.actor_user_id == actor_user_id,
            )
        if action_type is not None:
            statement = statement.where(
                SecurityAuditEvent.action_type == action_type,
            )
        if resource_type is not None:
            statement = statement.where(
                SecurityAuditEvent.resource_type == resource_type,
            )
        if resource_id is not None:
            statement = statement.where(
                SecurityAuditEvent.resource_id == resource_id,
            )
        events = self._db.scalars(
            statement.order_by(
                SecurityAuditEvent.created_at.desc(),
                SecurityAuditEvent.event_id.desc(),
            )
            .limit(limit)
            .offset(offset),
        ).all()
        return [
            AdminAuditEventResponse.model_validate(event)
            for event in events
        ]
