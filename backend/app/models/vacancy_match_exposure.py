from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class VacancyMatchExposure(Base):
    __tablename__ = "vacancy_match_exposures"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "vacancy_id",
            "exposure_date",
            name="vacancy_match_exposures_tenant_vacancy_date_key",
        ),
        Index(
            "vacancy_match_exposures_date_idx",
            "exposure_date",
            "exposure_id",
        ),
        Index(
            "vacancy_match_exposures_exposed_at_idx",
            "exposed_at",
            "exposure_id",
        ),
    )

    exposure_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        Identity(always=True),
        primary_key=True,
    )
    tenant_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "users.user_id",
            name="vacancy_match_exposures_tenant_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    vacancy_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "vacancies.vacancy_id",
            name="vacancy_match_exposures_vacancy_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    exposure_date: Mapped[date] = mapped_column(Date, nullable=False)
    exposed_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
