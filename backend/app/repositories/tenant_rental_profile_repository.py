from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.models.tenant_rental_profile import TenantRentalProfile


class TenantRentalProfileRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_for_tenant(
        self,
        tenant_id: int,
        *,
        for_update: bool = False,
    ) -> TenantRentalProfile | None:
        statement = (
            select(TenantRentalProfile)
            .options(
                selectinload(TenantRentalProfile.preferred_locations),
                selectinload(TenantRentalProfile.required_amenities),
            )
            .where(TenantRentalProfile.tenant_id == tenant_id)
        )
        if for_update:
            statement = statement.with_for_update(of=TenantRentalProfile).execution_options(populate_existing=True)
        return self._db.scalar(statement)

    def add(
        self,
        profile: TenantRentalProfile,
    ) -> TenantRentalProfile:
        self._db.add(profile)
        self._db.flush()
        return profile

    def count_discoverable(
        self,
        consent_version: str,
        today: date,
    ) -> int:
        statement = select(func.count(TenantRentalProfile.profile_id)).where(
            *self._discovery_filters(consent_version, today),
        )
        return int(self._db.scalar(statement) or 0)

    def list_discoverable(
        self,
        consent_version: str,
        today: date,
        *,
        limit: int,
        offset: int,
    ) -> list[TenantRentalProfile]:
        statement = (
            select(TenantRentalProfile)
            .options(
                selectinload(TenantRentalProfile.preferred_locations),
                selectinload(TenantRentalProfile.required_amenities),
            )
            .where(*self._discovery_filters(consent_version, today))
            .order_by(TenantRentalProfile.profile_id)
            .limit(limit)
            .offset(offset)
        )
        return list(self._db.scalars(statement).all())

    @staticmethod
    def _discovery_filters(
        consent_version: str,
        today: date,
    ) -> tuple[ColumnElement[bool], ...]:
        return (
            TenantRentalProfile.participation_status == "active",
            TenantRentalProfile.consent_version == consent_version,
            TenantRentalProfile.consented_at.is_not(None),
            TenantRentalProfile.maximum_budget.is_not(None),
            TenantRentalProfile.expected_move_in_date >= today,
            TenantRentalProfile.preferred_locations.any(),
        )
