"""Serialize blocker-producing rental writes with inventory lifecycle writes."""
from sqlalchemy import select
from sqlalchemy.orm import Session, lazyload

from app.core.config import get_settings
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing


def begin_sqlite_inventory_write(db: Session, *, required: bool = False) -> None:
    """Reserve a write transaction before reading inventory state on SQLite."""
    if db.get_bind().dialect.name != "sqlite" or not (required or get_settings().inventory_lifecycle_enabled):
        return
    connection = db.connection()
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def lock_listing_workflow(
    db: Session,
    listing_id,
    conflict: type[Exception],
    *,
    landlord_id: int | None = None,
    allow_archived: bool = False,
    missing: Exception | None = None,
    archived: Exception | None = None,
) -> None:
    """Acquire property, space and listing locks before any workflow row lock.

    The listing ID can be a scalar subquery for a vacancy, enquiry or lead.
    The caller still performs its normal authorisation and workflow checks.
    """
    # Lifecycle writes are only available on these two dialects.
    if db.get_bind().dialect.name not in {"postgresql", "sqlite"}:
        return
    begin_sqlite_inventory_write(db)
    observed = db.execute(
        select(
            Listing.listing_id,
            Listing.landlord_id,
            Listing.rentable_space_id,
            RentableSpace.property_id,
        ).outerjoin(
            RentableSpace, Listing.rentable_space_id == RentableSpace.rentable_space_id,
        ).where(Listing.listing_id == listing_id).execution_options(autoflush=False),
    ).one_or_none()
    if observed is None:
        if missing is not None:
            raise missing
        return

    expected_id, owner_id, space_id, property_id = observed
    if landlord_id is not None and landlord_id != owner_id:
        return
    parent = None
    if property_id is not None:
        parent = db.scalar(
            select(Property)
            .where(Property.property_id == property_id, Property.landlord_id == owner_id)
            .with_for_update(of=Property)
            .execution_options(populate_existing=True, autoflush=False),
        )
    space = None
    if space_id is not None:
        space = db.scalar(
            select(RentableSpace)
            .where(RentableSpace.rentable_space_id == space_id, RentableSpace.landlord_id == owner_id)
            .with_for_update(of=RentableSpace)
            .execution_options(populate_existing=True, autoflush=False),
        )
    listing = db.scalar(
        select(Listing).options(lazyload("*")).where(Listing.listing_id == expected_id)
        .with_for_update(of=Listing)
        .execution_options(populate_existing=True, autoflush=False),
    )
    if (
        listing is None
        or listing.landlord_id != owner_id
        or listing.rentable_space_id != space_id
        or (space_id is not None and (space is None or space.property_id != property_id))
        or (property_id is not None and parent is None)
    ):
        db.rollback()
        raise conflict("Inventory changed during this request. Refresh and retry.")
    if not allow_archived and (
        (space is not None and space.archived_at is not None)
        or (parent is not None and parent.archived_at is not None)
    ):
        db.rollback()
        raise archived or conflict("Restore the archived inventory before starting rental activity.")
