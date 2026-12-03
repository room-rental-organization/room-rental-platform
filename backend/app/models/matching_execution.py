from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MatchingExecution(Base):
    __tablename__ = "matching_executions"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('tenant_discovery', 'landlord_candidates')",
            name="matching_executions_direction_check",
        ),
        CheckConstraint(
            "eligible_candidates >= 0 AND returned_matches >= 0 "
            "AND execution_time_ms >= 0 AND scored_matches >= 0 "
            "AND score_0_20 >= 0 AND score_20_40 >= 0 "
            "AND score_40_60 >= 0 AND score_60_80 >= 0 "
            "AND score_80_100 >= 0 "
            "AND scored_matches = returned_matches "
            "AND score_0_20 + score_20_40 + score_40_60 + "
            "score_60_80 + score_80_100 = scored_matches",
            name="matching_executions_counts_check",
        ),
        Index(
            "matching_executions_executed_at_idx",
            "executed_at",
            "execution_id",
        ),
    )

    execution_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    direction: Mapped[str] = mapped_column(String(24), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    eligible_candidates: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    returned_matches: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    execution_time_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    scored_matches: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    score_sum: Mapped[Decimal] = mapped_column(
        Numeric(14, 2),
        nullable=False,
    )
    score_0_20: Mapped[int] = mapped_column(Integer, nullable=False)
    score_20_40: Mapped[int] = mapped_column(Integer, nullable=False)
    score_40_60: Mapped[int] = mapped_column(Integer, nullable=False)
    score_60_80: Mapped[int] = mapped_column(Integer, nullable=False)
    score_80_100: Mapped[int] = mapped_column(Integer, nullable=False)
