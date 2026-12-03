from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    event,
)
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, mapped_column

from app.db.base import Base


class SecurityAuditEvent(Base):
    __tablename__ = "security_audit_events"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'denied', 'failed')",
            name="security_audit_events_outcome_check",
        ),
        Index(
            "security_audit_events_created_idx",
            "created_at",
            "event_id",
        ),
        Index(
            "security_audit_events_resource_idx",
            "resource_type",
            "resource_id",
            "created_at",
        ),
        Index(
            "security_audit_events_actor_created_idx",
            "actor_user_id",
            "created_at",
        ),
    )

    event_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    outcome: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="success",
    )
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64))


@event.listens_for(Session, "before_flush")
def prevent_security_audit_mutation(
    session: Session,
    _flush_context: object,
    _instances: object,
) -> None:
    if any(
        isinstance(instance, SecurityAuditEvent)
        for instance in (*session.dirty, *session.deleted)
    ):
        raise ValueError("Security audit events are append-only.")


@event.listens_for(Session, "do_orm_execute")
def prevent_security_audit_bulk_mutation(
    execute_state: ORMExecuteState,
) -> None:
    if not (execute_state.is_update or execute_state.is_delete):
        return
    table = getattr(execute_state.statement, "table", None)
    if getattr(table, "name", None) == SecurityAuditEvent.__tablename__:
        raise ValueError("Security audit events are append-only.")
