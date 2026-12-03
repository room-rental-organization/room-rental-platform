from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SupportCase(Base):
    __tablename__ = "support_cases"
    __table_args__ = (
        CheckConstraint(
            "category IN ('account_assistance', 'listing_assistance', "
            "'verification_problem', 'payment_subscription_dispute', "
            "'technical_support', 'other')",
            name="support_cases_category_check",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_on_user', "
            "'resolved', 'closed')",
            name="support_cases_status_check",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="support_cases_priority_check",
        ),
        Index(
            "support_cases_requester_created_idx",
            "requester_user_id",
            "created_at",
            "case_id",
        ),
        Index(
            "support_cases_queue_idx",
            "status",
            "priority",
            "created_at",
        ),
    )

    case_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    requester_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="support_cases_requester_user_id_fkey",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    assigned_admin_user_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="support_cases_assigned_admin_user_id_fkey",
            ondelete="SET NULL",
        ),
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default="open",
    )
    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default="normal",
    )
    resolution_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )


class SupportCaseHistory(Base):
    __tablename__ = "support_case_history"
    __table_args__ = (
        CheckConstraint(
            "action IN ('created', 'assigned', 'status_changed', "
            "'priority_changed', 'note_added')",
            name="support_case_history_action_check",
        ),
        Index(
            "support_case_history_created_idx",
            "case_id",
            "created_at",
            "history_id",
        ),
    )

    history_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    case_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "support_cases.case_id",
            name="support_case_history_case_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    actor_user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="support_case_history_actor_user_id_fkey",
        ),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
