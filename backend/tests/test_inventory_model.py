from datetime import date, datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db.base import Base
from app.models.area import Area
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.user import User
from app.schemas.listing import LandlordListingResponse, ListingResponse


NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
DIGEST = b"a" * 32


@pytest.fixture
def inventory_db():
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            Base.metadata.create_all(connection)
            connection.commit()
            with Session(connection) as db:
                db.add(Area(area_id=1, name="Test area"))
                db.add_all(
                    User(
                        user_id=owner_id,
                        full_name=f"Owner {owner_id}",
                        phone_no=f"070000000{owner_id}",
                        email=f"owner{owner_id}@example.test",
                    )
                    for owner_id in (1, 2)
                )
                db.commit()
                yield db
    finally:
        engine.dispose()


def property_values(**overrides):
    return {
        "landlord_id": 1,
        "name": "Building",
        "area_id": 1,
        "private_address": "1 Private Street",
        "client_request_id": uuid4(),
        "create_request_hash": DIGEST,
        **overrides,
    }


def space_values(property_id, **overrides):
    return {
        "landlord_id": 1,
        "property_id": property_id,
        "name": "Room 1",
        "space_key": "room-1",
        "origin": "manual",
        "membership_confirmed_at": NOW,
        "membership_confirmed_by_user_id": 1,
        "client_request_id": uuid4(),
        "create_request_hash": DIGEST,
        **overrides,
    }


def listing_values(listing_id, **overrides):
    return {
        "listing_id": listing_id,
        "landlord_id": 1,
        "area_id": 1,
        "title": "Original advert",
        "description": "Original description",
        "room_type": "single_room",
        "monthly_rent": 2500,
        "deposit_amount": 1000,
        "address": "Existing display address",
        "date_available": date(2026, 12, 7),
        "status": "draft",
        **overrides,
    }


def add_property(db, **overrides):
    property_record = Property(**property_values(**overrides))
    db.add(property_record)
    db.flush()
    return property_record


def add_space(db, property_id, **overrides):
    space = RentableSpace(**space_values(property_id, **overrides))
    db.add(space)
    db.flush()
    return space


def assert_rejected(db, table, values, reason):
    with pytest.raises(IntegrityError, match=reason), db.begin_nested():
        db.execute(insert(table).values(**values))


def test_independent_inventory_and_legacy_listing(inventory_db):
    db = inventory_db
    building = add_property(db)
    other_building = add_property(db)
    first = add_space(db, building.property_id)
    second = add_space(db, building.property_id, space_key="room-2")
    other = add_space(db, other_building.property_id)
    provisional = RentableSpace(landlord_id=1, name="Legacy", origin="legacy_listing")
    first_listing = Listing(**listing_values(11), rentable_space=first)
    legacy_listing = Listing(**listing_values(12))
    db.add_all((provisional, first_listing, legacy_listing))
    db.flush()

    assert building.property_id != other_building.property_id
    assert building.created_at and building.updated_at and building.row_version == 1
    assert first.property == building
    assert first.kind == second.kind == "unit"
    assert first.rentable_space_id != second.rentable_space_id
    assert other.space_key == first.space_key
    assert provisional.property is None
    assert first_listing.rentable_space_id == first.rentable_space_id
    assert legacy_listing.rentable_space_id is None

    provisional.property = building
    provisional.space_key = "room-3"
    provisional.membership_confirmed_at = NOW
    provisional.membership_confirmed_by_user_id = 1
    db.flush()
    assert provisional.origin == "legacy_listing"
    assert provisional.row_version == 2
    assert provisional.client_request_id is None


def test_owner_and_canonical_listing_constraints(inventory_db):
    db = inventory_db
    assert_rejected(
        db, Property, property_values(landlord_id=999), "FOREIGN KEY",
    )
    building = add_property(db)
    assert_rejected(
        db, RentableSpace,
        space_values(building.property_id, landlord_id=2, membership_confirmed_by_user_id=2),
        "FOREIGN KEY",
    )
    space = add_space(db, building.property_id)
    assert_rejected(
        db, Listing, listing_values(10, landlord_id=2, rentable_space_id=space.rentable_space_id),
        "FOREIGN KEY",
    )
    db.execute(insert(Listing).values(**listing_values(11, rentable_space_id=space.rentable_space_id)))
    assert_rejected(
        db, Listing, listing_values(12, rentable_space_id=space.rentable_space_id),
        "UNIQUE constraint failed",
    )


def test_archived_space_retains_its_physical_key(inventory_db):
    db = inventory_db
    building = add_property(db)
    space = add_space(db, building.property_id)
    assert_rejected(
        db, RentableSpace, space_values(building.property_id), "UNIQUE constraint failed",
    )
    space.archived_at = NOW
    space.archived_by_user_id = 1
    db.flush()
    assert_rejected(
        db, RentableSpace, space_values(building.property_id), "UNIQUE constraint failed",
    )


@pytest.mark.parametrize("space_key", ["", "Room-1", "room 1", "room_1", "-room", "room-", "a--b", "é", "x" * 65, "a\x00x"])
def test_physical_key_format_is_enforced(inventory_db, space_key):
    db = inventory_db
    building = add_property(db)
    assert_rejected(
        db, RentableSpace, space_values(building.property_id, space_key=space_key),
        r"rentable_spaces_space_key_(format|length)_check",
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"property_id": None},
        {"space_key": None},
        {"membership_confirmed_at": None},
        {"membership_confirmed_by_user_id": None},
        {"membership_confirmed_by_user_id": 2},
        {
            "property_id": None, "space_key": None,
            "membership_confirmed_at": None, "membership_confirmed_by_user_id": None,
        },
        {"origin": "legacy_listing", "property_id": None},
    ],
)
def test_invalid_membership_states_are_rejected(inventory_db, changes):
    db = inventory_db
    building = add_property(db)
    values = space_values(building.property_id)
    values.update(changes)
    assert_rejected(db, RentableSpace, values, "rentable_spaces_membership_check")


def test_create_keys_are_owner_scoped_and_digests_are_required(inventory_db):
    db = inventory_db
    key = UUID(int=4)
    building = add_property(db, client_request_id=key)
    other = add_property(db, landlord_id=2, client_request_id=key)
    add_space(db, building.property_id, client_request_id=key)
    add_space(
        db, other.property_id, landlord_id=2, membership_confirmed_by_user_id=2,
        client_request_id=key,
    )
    assert_rejected(db, Property, property_values(client_request_id=key), "UNIQUE constraint failed")
    assert_rejected(
        db, RentableSpace, space_values(building.property_id, space_key="room-2", client_request_id=key),
        "UNIQUE constraint failed",
    )
    assert_rejected(db, Property, property_values(create_request_hash=b"x"), "properties_digest_check")
    for changes in (
        {"client_request_id": None, "create_request_hash": None},
        {"client_request_id": None},
        {"create_request_hash": None},
        {"create_request_hash": b"x"},
        {"origin": "legacy_listing", "create_request_hash": None},
    ):
        assert_rejected(
            db, RentableSpace, space_values(building.property_id, space_key="room-2", **changes),
            "rentable_spaces_request_check",
        )


@pytest.mark.parametrize("archive_fields", [{"archived_at": NOW}, {"archived_by_user_id": 1}])
def test_archive_fields_must_be_paired(inventory_db, archive_fields):
    db = inventory_db
    building = add_property(db)
    assert_rejected(db, Property, property_values(**archive_fields), "properties_archive_check")
    assert_rejected(
        db, RentableSpace, space_values(building.property_id, **archive_fields),
        "rentable_spaces_archive_check",
    )


def test_nonblank_names_and_positive_versions(inventory_db):
    db = inventory_db
    building = add_property(db)
    for table, values, name in (
        (Property, property_values(), "properties"),
        (RentableSpace, space_values(building.property_id), "rentable_spaces"),
    ):
        assert_rejected(db, table, {**values, "name": " \t\n"}, f"{name}_name_format_check")
        assert_rejected(db, table, {**values, "row_version": 0}, f"{name}_version_check")


def test_orm_optimistic_version_rejects_stale_updates(inventory_db):
    db = inventory_db
    building = add_property(db)
    space = add_space(db, building.property_id)
    db.commit()
    for record, key in (
        (building, building.property_id),
        (space, space.rentable_space_id),
    ):
        with Session(db.get_bind()) as concurrent:
            stale = concurrent.get(type(record), key)
            concurrent.expunge(stale)
            concurrent.commit()
            record.name = "Current update"
            db.commit()
            assert record.row_version == 2
            db.commit()

            stale.name = "Stale update"
            concurrent.add(stale)
            with pytest.raises(StaleDataError):
                concurrent.flush()
            concurrent.rollback()


def test_listing_response_contract_excludes_inventory(inventory_db):
    db = inventory_db
    building = add_property(db)
    space = add_space(db, building.property_id)
    listing = Listing(**listing_values(11, rentable_space_id=space.rentable_space_id))
    db.add(listing)
    db.flush()
    for schema in (ListingResponse, LandlordListingResponse):
        data = schema.model_validate(listing).model_dump()
        assert data["listing_id"] == 11
        assert data["monthly_rent"] == 2500
        assert not {"rentable_space_id", "property_id", "private_address"} & data.keys()
