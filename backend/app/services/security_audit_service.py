import re
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.request_context import get_request_id
from app.models.role import Role
from app.models.security_audit import SecurityAuditEvent
from app.models.user_role import UserRole
from app.services.abuse_monitoring_service import AbuseMonitoringService


_EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_PHONE_OR_ID_PATTERN = re.compile(r"(?<!\w)\+?[\d][\d\s().-]{6,}\d(?!\w)")
_TOKEN_PATTERN = re.compile(
    r"\b(?:Bearer\s+)?eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    r"(?:\.[A-Za-z0-9_-]{10,})?\b",
    re.IGNORECASE,
)


def sanitize_audit_reason(reason: str | None) -> str | None:
    if reason is None:
        return None
    normalized = " ".join(reason.split())
    normalized = _TOKEN_PATTERN.sub("[redacted token]", normalized)
    normalized = _EMAIL_PATTERN.sub("[redacted email]", normalized)
    normalized = _PHONE_OR_ID_PATTERN.sub("[redacted number]", normalized)
    return normalized[:500] or None


def record_security_audit(
    db: Session,
    *,
    actor_user_id: int | None,
    actor_role: str,
    action_type: str,
    resource_type: str,
    resource_id: int | str | None,
    outcome: str = "success",
    reason: str | None = None,
    monitor_abuse: bool = False,
) -> SecurityAuditEvent:
    if outcome not in {"success", "denied", "failed"}:
        raise ValueError("Unsupported security audit outcome.")
    event = SecurityAuditEvent(
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        action_type=action_type,
        resource_type=resource_type,
        resource_id=None if resource_id is None else str(resource_id),
        outcome=outcome,
        reason=sanitize_audit_reason(reason),
        request_id=get_request_id(),
    )
    db.add(event)
    if monitor_abuse:
        AbuseMonitoringService(db).evaluate_event(event)
    return event


def actor_role_for_user(db: Session, user_id: int) -> str:
    roles: Sequence[str] = db.scalars(
        select(Role.name)
        .join(UserRole, UserRole.role_id == Role.role_id)
        .where(UserRole.user_id == user_id)
        .order_by(Role.name),
    ).all()
    return ",".join(roles) if roles else "unknown"
