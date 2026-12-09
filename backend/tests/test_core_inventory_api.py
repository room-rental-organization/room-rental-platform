from base64 import b64decode
from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.pool import StaticPool

from app.api.v1.router import api_router
from app.core import security
from app.db.base import Base
from app.db.session import get_db
from app.models.area import Area
from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.role import Role
from app.models.security_audit import SecurityAuditEvent
from app.models.trust_verification import TrustVerificationRequest
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.inventory import MembershipConfirmation, PropertyCreate, PropertyUpdate, RentableSpaceCreate
from app.schemas.listing import ListingResponse
from app.services.assistant_graph import _public_listing_payload
from app.services.inventory_service import InventoryService, InventoryStaleVersionError


PROPERTIES = "/api/v1/users/me/properties"
SPACES = "/api/v1/users/me/rentable-spaces"
NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


@pytest.fixture
def inventory_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON").close()

    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all(
                User(
                    user_id=index, full_name=f"Fixture user {index}",
                    email=f"user{index}@example.test", phone_no=f"070000000{index}",
                )
                for index in (1, 2, 3)
            )
            db.add_all((Area(area_id=1, name="Fixture Area"), Role(role_id=1, name="landlord"),
                        Role(role_id=2, name="tenant")))
            db.flush()
            db.add_all(UserRole(user_id=user_id, role_id=role_id) for user_id, role_id in ((1, 1), (2, 1), (3, 2)))
            db.commit()
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def api(inventory_engine, monkeypatch):
    app = FastAPI()
    app.include_router(api_router)

    def fixture_db():
        with Session(inventory_engine) as db:
            yield db

    app.dependency_overrides[get_db] = fixture_db
    monkeypatch.setattr(security, "_get_jwt_secret", lambda: "isolated-inventory-fixture-key-only")
    with TestClient(app) as client:
        yield client


def auth(user_id=1, **headers):
    return {"Authorization": f"Bearer {security.create_access_token(user_id)}", **headers}


def property_input(**changes):
    return {
        "name": "Fixture property",
        "area_id": 1,
        "private_address": "Private fixture address",
        "client_request_id": str(uuid4()),
        **changes,
    }


def space_input(**changes):
    return {
        "name": "Fixture room",
        "space_key": "room-1",
        "confirmed": True,
        "client_request_id": str(uuid4()),
        **changes,
    }


def post_property(api, user_id=1, **changes):
    response = api.post(PROPERTIES, json=property_input(**changes), headers=auth(user_id))
    assert response.status_code == 201, response.text
    return response.json()["property_id"]


def test_updates_one_hundred_room_defaults_atomically(api):
    property_id = post_property(api)
    register_path = f"{PROPERTIES}/{property_id}/rentable-spaces/bulk"
    targets = []
    for start in range(0, 100, 30):
        declarations = []
        for index in range(start, min(start + 30, 100)):
            room = space_input(name=f"Group room {index}", space_key=f"group-room-{index}")
            room.pop("confirmed")
            declarations.append(room)
        response = api.post(register_path, json={"confirmed": True, "rooms": declarations}, headers=auth())
        assert response.status_code == 201, response.text
        targets.extend({"rentable_space_id": room["rentable_space_id"], "row_version": room["row_version"]}
                       for room in response.json()["rooms"])

    defaults_path = f"{PROPERTIES}/{property_id}/room-defaults"
    stale = [*targets[:-1], {**targets[-1], "row_version": 99}]
    assert api.patch(defaults_path, json={"rooms": stale, "defaults": {"monthly_rent": "3100"}}, headers=auth()).status_code == 412
    first_room = api.get(f'{SPACES}/{targets[0]["rentable_space_id"]}', headers=auth()).json()
    assert first_room["advertisement_defaults"] is None
    saved = api.patch(defaults_path, json={"rooms": targets, "defaults": {"monthly_rent": "3100"}}, headers=auth())
    assert saved.status_code == 200, saved.text
    assert len(saved.json()) == 100
    assert all(room["advertisement_defaults"]["monthly_rent"] == "3100" for room in saved.json())


def test_inventory_reads_work_before_registration_metadata_migration(api, inventory_engine):
    property_id = post_property(api, location={"source": "manual"}, facility_ids=[])
    second_property_id = post_property(api, name="Second")
    post_property(api, user_id=2, name="Other owner's property")
    room = api.post(f"{PROPERTIES}/{property_id}/rentable-spaces", json=space_input(
        advertisement_defaults={"monthly_rent": "2500"},
    ), headers=auth())
    assert room.status_code == 201, room.text
    room_id = room.json()["rentable_space_id"]
    assert api.get(f"{PROPERTIES}/{property_id}", headers=auth()).json()["location"]["source"] == "manual"
    assert api.get(f"{SPACES}/{room_id}", headers=auth()).json()["advertisement_defaults"]["monthly_rent"] == "2500"

    # Reproduce a server running against the predecessor schema using only the in-memory fixture.
    with inventory_engine.begin() as db:
        db.exec_driver_sql("ALTER TABLE properties DROP COLUMN location")
        db.exec_driver_sql("ALTER TABLE properties DROP COLUMN facility_ids")
        db.exec_driver_sql("ALTER TABLE rentable_spaces DROP COLUMN advertisement_defaults")

    summary = api.get("/api/v1/users/me/inventory/summary", headers=auth())
    assert summary.json()["active_managed_spaces"] == 1
    properties = api.get(PROPERTIES, params={"limit": 1, "archived": False, "space_counts": True}, headers=auth())
    assert properties.status_code == 200, properties.text
    assert properties.headers["cache-control"] == "private, no-store"
    first = properties.json()["items"][0]
    assert first["property_id"] == property_id
    assert first["space_counts"]["active_managed_spaces"] == 1
    assert first["space_counts"]["spaces_without_recorded_rental_status"] == 1
    assert first["location"] is None and first["facility_ids"] is None
    assert properties.json()["next_cursor"] == property_id
    second = api.get(PROPERTIES, params={"cursor": property_id}, headers=auth()).json()
    assert [item["property_id"] for item in second["items"]] == [second_property_id]

    detail = api.get(f"{PROPERTIES}/{property_id}", headers=auth())
    assert detail.status_code == 200 and detail.headers["etag"] == '"1"'
    assert api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth()).json()["active_managed_spaces"] == 1
    rooms = api.get(SPACES, params={"property_id": property_id}, headers=auth())
    assert rooms.status_code == 200, rooms.text
    assert [item["rentable_space_id"] for item in rooms.json()["items"]] == [room_id]
    assert rooms.json()["items"][0]["advertisement_defaults"] is None
    assert api.get(f"{SPACES}/{room_id}", headers=auth()).status_code == 200
    assert api.get(f"{PROPERTIES}/{property_id}", headers=auth(2)).status_code == 404
    assert api.get(f"{SPACES}/{room_id}", headers=auth(2)).status_code == 404


def test_property_registration_on_predecessor_preserves_replay_and_refuses_to_drop_details(api, inventory_engine):
    with inventory_engine.begin() as db:
        db.exec_driver_sql("ALTER TABLE properties DROP COLUMN location")
        db.exec_driver_sql("ALTER TABLE properties DROP COLUMN facility_ids")

    manual = property_input(location={"source": "manual"})
    created = api.post(PROPERTIES, json=manual, headers=auth())
    assert created.status_code == 201, created.text
    assert created.json()["private_address"] == manual["private_address"]
    assert created.json()["name"] == manual["name"]
    assert created.headers["location"].endswith(f"/properties/{created.json()['property_id']}")
    assert created.headers["etag"] == '"1"'
    replay = api.post(PROPERTIES, json=manual, headers=auth())
    assert replay.status_code == 200 and replay.json() == created.json()
    assert api.post(PROPERTIES, json={**manual, "name": "Changed name"}, headers=auth()).status_code == 409

    enriched = property_input(
        name="Property with facilities", facility_ids=[],
        location={"source": "google_street_selection", "google_place_id": "synthetic-place"},
    )
    rejected = api.post(PROPERTIES, json=enriched, headers=auth())
    assert rejected.status_code == 503
    assert rejected.json()["detail"]["code"] == "property_registration_schema_outdated"
    assert len(api.get(PROPERTIES, headers=auth()).json()["items"]) == 1
    basic = property_input(name=enriched["name"], private_address=enriched["private_address"])
    assert api.post(PROPERTIES, json=basic, headers=auth()).status_code == 201
    assert len(api.get(PROPERTIES, headers=auth()).json()["items"]) == 2


def test_property_cover_is_private_and_replaceable(api):
    property_id = post_property(api)
    path = f"{PROPERTIES}/{property_id}/cover-photo"
    png = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNwbzAFAAIOAP3jeuPmAAAAAElFTkSuQmCC")
    assert api.get(path, headers=auth()).status_code == 404
    assert api.put(path, files={"photo": ("fake.png", b"html", "image/png")}, headers=auth()).status_code == 415
    assert api.put(path, files={"photo": ("large.png", png + b"x" * (2 * 1024 * 1024), "image/png")},
                   headers=auth()).status_code == 413
    assert api.put(path, files={"photo": ("cover.png", png, "image/png")}, headers=auth(2)).status_code == 404
    saved = api.put(path, files={"photo": ("cover.png", png, "image/png")}, headers=auth())
    assert saved.status_code == 204, saved.text
    assert api.put(path, files={"photo": ("replacement.png", png, "image/png")}, headers=auth()).status_code == 204
    response = api.get(path, headers=auth())
    assert response.content == png
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert api.get(path, headers=auth(2)).status_code == 404
    assert api.get(path).status_code == 401
    assert api.delete(path, headers=auth(2)).status_code == 404
    assert api.delete(path, headers=auth()).status_code == 204
    assert api.get(path, headers=auth()).status_code == 404


def test_apply_room_defaults_is_partial_owner_scoped_and_atomic(api):
    property_id = post_property(api)
    path = f"{PROPERTIES}/{property_id}/rentable-spaces"
    room_ids = []
    for number in (1, 2):
        result = api.post(path, json=space_input(
            name=f"Room {number}", space_key=f"room-{number}",
            advertisement_defaults={"description": f"Room {number} description", "monthly_rent": "2600"},
        ), headers=auth())
        assert result.status_code == 201, result.text
        room_ids.append(result.json()["rentable_space_id"])
    edit_path = f"{PROPERTIES}/{property_id}/room-defaults"
    targets = [{"rentable_space_id": room_id, "row_version": 1} for room_id in room_ids]
    payload = {"rooms": targets, "defaults": {"monthly_rent": "3000"}}
    assert api.patch(edit_path, json=payload, headers=auth(2)).status_code == 404
    stale = {**payload, "rooms": [targets[0], {**targets[1], "row_version": 99}]}
    assert api.patch(edit_path, json=stale, headers=auth()).status_code == 412
    before = api.get(f"{SPACES}/{room_ids[0]}", headers=auth()).json()
    assert before["advertisement_defaults"]["monthly_rent"] == "2600" and before["row_version"] == 1
    updated = api.patch(edit_path, json=payload, headers=auth())
    assert updated.status_code == 200, updated.text
    for index, room in enumerate(updated.json(), start=1):
        assert room["row_version"] == 2
        assert room["listing_id"] is None
        assert room["advertisement_defaults"]["monthly_rent"] == "3000"
        assert room["advertisement_defaults"]["description"] == f"Room {index} description"
    summary = api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth()).json()
    assert summary["active_managed_spaces"] == 2
    assert summary["spaces_with_open_vacancies"] == 0


def seed_provisional(engine, landlord_id=1):
    with Session(engine) as db:
        space = RentableSpace(landlord_id=landlord_id, name="Legacy fixture", origin="legacy_listing")
        db.add(space)
        db.flush()
        identifier = space.rentable_space_id
        db.commit()
        return identifier


def test_property_create_read_metadata_version_and_normalized_replay(api):
    original = property_input(name="  Fixture property  ")
    create = api.post(PROPERTIES, json=original, headers=auth())
    assert create.status_code == 201, create.text
    path = create.headers["location"]
    assert path == f'{PROPERTIES}/{create.json()["property_id"]}'
    assert create.headers["etag"] == '"1"'
    assert create.headers["cache-control"] == "private, no-store"
    assert create.json()["name"] == "Fixture property"
    assert create.json()["private_address"] == "Private fixture address"
    assert not {"client_request_id", "create_request_hash", "landlord_id"} & create.json().keys()
    assert api.get(path, headers=auth()).json() == create.json()

    update = api.patch(
        path, json={"name": "Updated", "private_address": None}, headers=auth(**{"If-Match": '"1"'}),
    )
    assert update.status_code == 200, update.text
    assert update.json()["area_id"] == 1
    assert update.json()["private_address"] is None
    assert update.headers["etag"] == '"2"'

    original["name"] = "Fixture property"
    replay = api.post(PROPERTIES, json=original, headers=auth())
    assert replay.status_code == 200
    assert replay.json() == update.json()
    assert replay.headers["etag"] == '"2"'
    assert "location" not in replay.headers
    assert api.post(PROPERTIES, json={**original, "name": "Changed"}, headers=auth()).status_code == 409
    # The same request ID is independent for a different authenticated owner.
    assert api.post(PROPERTIES, json=original, headers=auth(2)).status_code == 201


def test_spaces_are_independent_with_normalized_key_and_owner_scoped_replay(api):
    parent = post_property(api)
    other_parent = post_property(api)
    foreign_parent = post_property(api, 2)
    original = space_input(space_key=" ROOM-1 ")
    first = api.post(f"{PROPERTIES}/{parent}/rentable-spaces", json=original, headers=auth())
    assert first.status_code == 201, first.text
    path = first.headers["location"]
    assert path == f'{SPACES}/{first.json()["rentable_space_id"]}'
    assert first.json()["space_key"] == "room-1"
    assert first.json()["membership_state"] == "confirmed"
    assert first.json()["listing_id"] is None

    second = api.post(
        f"{PROPERTIES}/{parent}/rentable-spaces", json=space_input(space_key="room-2"), headers=auth(),
    )
    assert second.status_code == 201
    assert second.json()["rentable_space_id"] != first.json()["rentable_space_id"]
    duplicate = api.post(f"{PROPERTIES}/{parent}/rentable-spaces", json=space_input(), headers=auth())
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "That space key is already used in this property."}

    patch = api.patch(path, json={"name": "Edited room"}, headers=auth(**{"If-Match": '"1"'}))
    assert patch.status_code == 200
    assert patch.headers["etag"] == '"2"'
    detail = api.get(path, headers=auth()).json()
    assert {key: detail[key] for key in patch.json()} == patch.json()
    assert "rental_state" in detail
    original["space_key"] = "room-1"
    replay = api.post(f"{PROPERTIES}/{parent}/rentable-spaces", json=original, headers=auth())
    assert replay.status_code == 200 and replay.json() == patch.json()
    assert api.post(f"{PROPERTIES}/{other_parent}/rentable-spaces", json=original, headers=auth()).status_code == 409
    assert api.post(f"{PROPERTIES}/{foreign_parent}/rentable-spaces", json=original, headers=auth(2)).status_code == 201
    assert api.post(f"{PROPERTIES}/{other_parent}/rentable-spaces", json=space_input(), headers=auth()).status_code == 201


def test_role_and_object_boundaries(api, inventory_engine):
    owned = post_property(api)
    provisional = seed_provisional(inventory_engine)
    assert api.get(PROPERTIES).status_code == 401
    assert api.get(SPACES, headers=auth(3)).status_code == 403

    requests = (
        ("GET", f"{PROPERTIES}/{owned}", None),
        ("PATCH", f"{PROPERTIES}/{owned}", {"name": "Other"}),
        ("GET", f"{SPACES}/{provisional}", None),
        ("PATCH", f"{SPACES}/{provisional}", {"name": "Other"}),
        ("GET", f"{SPACES}?property_id={owned}", None),
        ("POST", f"{PROPERTIES}/{owned}/rentable-spaces", space_input()),
        ("POST", f"{SPACES}/{provisional}/confirm-membership",
         {"property_id": owned, "space_key": "room-b", "confirmed": True}),
    )
    for method, path, payload in requests:
        response = api.request(method, path, json=payload, headers=auth(2, **{"If-Match": '"1"'}))
        assert response.status_code == 404, response.text
        assert response.json() == {"detail": "Inventory resource not found."}
    assert api.get(PROPERTIES, headers=auth(2)).json()["items"] == []
    assert api.get(SPACES, headers=auth(2)).json()["items"] == []


@pytest.mark.parametrize("changes", [
    {"landlord_id": 2}, {"owner_id": 2}, {"name": " \t"}, {"name": "a\x00b"},
    {"private_address": ""}, {"area_id": True}, {"area_id": 999}, {"area_id": 2**63},
    {"archived_at": None}, {"client_request_id": "no-uuid"},
])
def test_property_rejects_invalid_input(api, changes):
    assert api.post(PROPERTIES, json=property_input(**changes), headers=auth()).status_code == 422


@pytest.mark.parametrize("changes", [
    {"confirmed": False}, {"confirmed": 1}, {"confirmed": "true"},
    {"space_key": "é-1"}, {"space_key": "room--1"}, {"space_key": "x" * 65},
    {"landlord_id": 2}, {"listing_id": 3}, {"property_id": 1},
])
def test_space_rejects_bad_consent_key_and_immutable_fields(api, changes):
    parent = post_property(api)
    response = api.post(f"{PROPERTIES}/{parent}/rentable-spaces", json=space_input(**changes), headers=auth())
    assert response.status_code == 422


@pytest.mark.parametrize("if_match,expected", [
    (None, 428), ('W/"1"', 422), ('*', 422), ('"01"', 422), ('"1", "2"', 422),
    ('"9223372036854775808"', 422), ('"2"', 412),
])
def test_invalid_missing_and_stale_preconditions(api, inventory_engine, if_match, expected):
    parent = post_property(api)
    space = seed_provisional(inventory_engine)
    headers = auth(**({"If-Match": if_match} if if_match is not None else {}))
    for method, path, body in (
        ("PATCH", f"{PROPERTIES}/{parent}", {"name": "Changed"}),
        ("PATCH", f"{SPACES}/{space}", {"name": "Changed"}),
        ("POST", f"{SPACES}/{space}/confirm-membership",
         {"property_id": parent, "space_key": "room-1", "confirmed": True}),
    ):
        assert api.request(method, path, json=body, headers=headers).status_code == expected
    assert api.get(f"{SPACES}/{space}", headers=auth()).json()["membership_state"] == "provisional"


def test_metadata_patch_and_repeated_precondition_headers_are_rejected(api, inventory_engine):
    parent = post_property(api)
    space = seed_provisional(inventory_engine)
    for path, payload in (
        (f"{PROPERTIES}/{parent}", {}),
        (f"{PROPERTIES}/{parent}", {"name": None}),
        (f"{PROPERTIES}/{parent}", {"name": "  "}),
        (f"{PROPERTIES}/{parent}", {"landlord_id": 2}),
        (f"{SPACES}/{space}", {"name": "Room", "property_id": parent}),
        (f"{SPACES}/{space}", {"name": "Room", "space_key": "other"}),
    ):
        assert api.patch(path, json=payload, headers=auth(**{"If-Match": '"1"'})).status_code == 422
    duplicate_headers = [*auth().items(), ("If-Match", '"1"'), ("If-Match", '"2"')]
    assert api.patch(f"{PROPERTIES}/{parent}", json={"name": "Room"}, headers=duplicate_headers).status_code == 422
    assert api.get(f"{PROPERTIES}/{parent}", headers=auth()).headers["etag"] == '"1"'
    assert api.get(f"{SPACES}/{space}", headers=auth()).headers["etag"] == '"1"'


def test_property_and_space_pagination_and_filters(api, inventory_engine):
    active = post_property(api)
    archived = post_property(api)
    post_property(api, 2)
    provisional = seed_provisional(inventory_engine)
    foreign = seed_provisional(inventory_engine, 2)
    space = api.post(f"{PROPERTIES}/{active}/rentable-spaces", json=space_input(), headers=auth()).json()
    with Session(inventory_engine) as db:
        for model, identifier in (
            (Property, archived), (RentableSpace, space["rentable_space_id"]),
        ):
            item = db.get(model, identifier)
            item.archived_at = NOW
            item.archived_by_user_id = 1
        db.commit()
    page1 = api.get(f"{PROPERTIES}?limit=1", headers=auth()).json()
    assert [item["property_id"] for item in page1["items"]] == [active]
    page2 = api.get(f'{PROPERTIES}?limit=1&cursor={page1["next_cursor"]}', headers=auth()).json()
    assert [item["property_id"] for item in page2["items"]] == [archived]
    assert page2["next_cursor"] is None
    assert api.get(f"{PROPERTIES}?archived=true", headers=auth()).json()["items"] == page2["items"]
    assert api.get(f"{PROPERTIES}?archived=false", headers=auth()).json()["items"] == page1["items"]
    assert api.get(f"{PROPERTIES}?limit=101", headers=auth()).status_code == 422

    spaces = api.get(f"{SPACES}?limit=1", headers=auth()).json()
    assert [item["rentable_space_id"] for item in spaces["items"]] == [provisional]
    assert spaces["next_cursor"] == provisional
    next_spaces = api.get(f"{SPACES}?cursor={provisional}&limit=1", headers=auth()).json()
    assert [item["rentable_space_id"] for item in next_spaces["items"]] == [space["rentable_space_id"]]
    assert next_spaces["next_cursor"] is None
    assert foreign != provisional
    assert api.get(f"{SPACES}?archived=false&provisional=true", headers=auth()).json()["items"] == spaces["items"]
    assert api.get(f"{SPACES}?property_id={active}&archived=true&provisional=false", headers=auth()).json()["items"] == next_spaces["items"]


def test_property_search_is_owner_scoped_literal_and_paginated(api, inventory_engine):
    spring = post_property(api, name="Spring Grove")
    percent = post_property(api, name="Spring% House", area_id=None)
    archived = post_property(api, name="Spring Cottage")
    post_property(api, 2, name="Spring House")
    with Session(inventory_engine) as db:
        archived_property = db.get(Property, archived)
        archived_property.archived_at = NOW
        archived_property.archived_by_user_id = 1
        db.commit()

    params = {"query": " SpRiNg ", "archived": False, "limit": 1, "space_counts": True}
    response = api.get(PROPERTIES, params=params, headers=auth())
    assert response.headers["cache-control"] == "private, no-store"
    first = response.json()
    assert [row["property_id"] for row in first["items"]] == [spring]
    second = api.get(PROPERTIES, params={**params, "cursor": first["next_cursor"]}, headers=auth()).json()
    assert [row["property_id"] for row in second["items"]] == [percent]
    assert second["next_cursor"] is None

    for query, include_archived, expected in (
        ("fixture area", False, [spring]),
        ("spring%", False, [percent]),
        ("spring", True, [archived]),
        ("private fixture address", False, []),
    ):
        matches = api.get(PROPERTIES, params={"query": query, "archived": include_archived}, headers=auth())
        assert [row["property_id"] for row in matches.json()["items"]] == expected
    assert api.get(PROPERTIES, params={"query": "x" * 151}, headers=auth()).status_code == 422


def test_confirmation_preserves_listing_and_records_safe_audit(api, inventory_engine):
    property_id = post_property(api)
    other_property = post_property(api)
    space = seed_provisional(inventory_engine)
    with Session(inventory_engine) as db:
        listing = Listing(
            listing_id=100, landlord_id=1, area_id=1, rentable_space_id=space,
            title="Public room", description="Public description", room_type="single_room",
            monthly_rent=2400, deposit_amount=900, address="Public location",
            date_available=date(2026, 12, 7), status="active",
        )
        db.add(listing)
        db.flush()
        db.add(ListingModeration(moderation_id=1, listing_id=100, admin_id=1, decision="approved"))
        db.commit()
        original_listing = db.execute(select(Listing.__table__)).one()

    public_before = api.get("/api/v1/listings").json()
    assert len(public_before) == 1
    legacy_before = api.get("/api/v1/users/me/listings", headers=auth()).json()
    before = api.get(f"{SPACES}/{space}", headers=auth()).json()
    assert before["membership_state"] == "provisional" and before["listing_id"] == 100

    confirm = f"{SPACES}/{space}/confirm-membership"
    changes = {"property_id": property_id, "space_key": " ROOM-2 ", "confirmed": True}
    response = api.post(confirm, json=changes, headers=auth(**{"If-Match": '"1"'}))
    assert response.status_code == 200, response.text
    assert response.json()["rentable_space_id"] == space
    assert response.json()["listing_id"] == 100
    assert response.json()["membership_state"] == "confirmed"
    assert response.json()["space_key"] == "room-2"
    assert response.headers["etag"] == '"2"'
    assert api.post(confirm, json=changes, headers=auth(**{"If-Match": '"1"'})).status_code == 412
    for prop in (property_id, other_property):
        assert api.post(
            confirm, json={**changes, "property_id": prop}, headers=auth(**{"If-Match": '"2"'}),
        ).status_code == 409
    assert api.patch(
        f"{SPACES}/{space}", json={"name": "No relink", "listing_id": 222},
        headers=auth(**{"If-Match": '"2"'}),
    ).status_code == 422

    assert api.get("/api/v1/listings").json() == public_before
    assert api.get("/api/v1/users/me/listings", headers=auth()).json() == legacy_before
    with Session(inventory_engine) as db:
        persisted = db.get(RentableSpace, space)
        assert persisted.origin == "legacy_listing" and persisted.membership_confirmed_by_user_id == 1
        assert db.execute(select(Listing.__table__)).one() == original_listing
        assert db.scalar(select(func.count()).select_from(TrustVerificationRequest)) == 0
        entry = db.scalars(select(SecurityAuditEvent)).one()
        assert (entry.actor_user_id, entry.resource_id, entry.reason) == (1, str(space), None)
        assert entry.action_type == "inventory.membership_confirmed"
        ai = _public_listing_payload(ListingResponse.model_validate(db.get(Listing, 100)), {})
        for data in (legacy_before[0], public_before[0], ai["listing"]):
            assert not {"property_id", "rentable_space_id", "private_address", "space_key"} & data.keys()


def test_archived_or_conflicting_targets_leave_provisional_unchanged(api, inventory_engine):
    archived = post_property(api)
    active = post_property(api)
    foreign = post_property(api, 2)
    probe = api.post(f"{PROPERTIES}/{active}/rentable-spaces", json=space_input(), headers=auth())
    assert probe.status_code == 201
    space = seed_provisional(inventory_engine)
    with Session(inventory_engine) as db:
        item = db.get(Property, archived)
        item.archived_at = NOW
        item.archived_by_user_id = 1
        db.commit()
    assert api.post(f"{PROPERTIES}/{archived}/rentable-spaces", json=space_input(), headers=auth()).status_code == 409
    for parent, expected in ((archived, 409), (foreign, 404), (active, 409)):
        response = api.post(
            f"{SPACES}/{space}/confirm-membership",
            json={"property_id": parent, "space_key": "room-1", "confirmed": True},
            headers=auth(**{"If-Match": '"1"'}),
        )
        assert response.status_code == expected, response.text
    current = api.get(f"{SPACES}/{space}", headers=auth())
    assert current.headers["etag"] == '"1"'
    assert current.json()["membership_state"] == "provisional"
    with Session(inventory_engine) as db:
        assert db.scalar(select(func.count()).select_from(SecurityAuditEvent)) == 0


@pytest.mark.parametrize("resource", ["property", "space"])
def test_creation_recovers_database_uniqueness_race(inventory_engine, monkeypatch, resource):
    with Session(inventory_engine) as db:
        service = InventoryService(db)
        prop, _ = service.create_property(1, PropertyCreate.model_validate(property_input()))
        if resource == "property":
            changes = PropertyCreate.model_validate(property_input())
            create = lambda: service.create_property(1, changes)
        else:
            changes = RentableSpaceCreate.model_validate(space_input())
            create = lambda: service.create_space(1, prop.property_id, changes)
        created, _ = create()
        lookup = getattr(service, f"_{resource}_for_request")
        first = True

        def miss_once(*args):
            nonlocal first
            if first:
                first = False
                return None
            return lookup(*args)

        monkeypatch.setattr(service, f"_{resource}_for_request", miss_once)
        replay, was_created = create()
        assert not was_created
        assert replay == created


def test_confirmation_audit_and_membership_roll_back_together(inventory_engine):
    space = seed_provisional(inventory_engine)
    with Session(inventory_engine) as db:
        service = InventoryService(db)
        parent, _ = service.create_property(1, PropertyCreate.model_validate(property_input()))

        def fail_commit(_session):
            raise SQLAlchemyError("synthetic commit failure")

        event.listen(db, "before_commit", fail_commit, once=True)
        with pytest.raises(SQLAlchemyError):
            service.confirm_membership(1, space, 1, MembershipConfirmation(
                property_id=parent.property_id, space_key="room-1", confirmed=True,
            ))
        assert service.get_space(1, space).membership_state == "provisional"
        assert service.get_space(1, space).row_version == 1
        assert db.scalar(select(func.count()).select_from(SecurityAuditEvent)) == 0


def test_service_maps_stale_flush_to_version_error(inventory_engine, monkeypatch):
    with Session(inventory_engine) as db:
        service = InventoryService(db)
        prop, _ = service.create_property(1, PropertyCreate.model_validate(property_input()))

        flush = db.flush

        def stale_flush():
            if db.dirty:
                raise StaleDataError("synthetic competing write")
            flush()

        monkeypatch.setattr(db, "flush", stale_flush)
        with pytest.raises(InventoryStaleVersionError):
            service.update_property(1, prop.property_id, 1, PropertyUpdate(name="Changed"))
        assert not db.in_transaction()
