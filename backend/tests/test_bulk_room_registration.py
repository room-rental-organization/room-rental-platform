from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead
from app.models.listing import Listing
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.security_audit import SecurityAuditEvent
from app.models.trust_verification import TrustVerificationRequest
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.inventory import MAX_BULK_ROOMS, BulkRoomRegistration
from app.services.inventory_service import InventoryBulkRegistrationError, InventoryService

from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property, space_input
from test_inventory_lifecycle import add_listing


def bulk_path(property_id):
    return f"{PROPERTIES}/{property_id}/rentable-spaces/bulk"


def declaration(position, **overrides):
    return {
        "name": f"  Fixture room {position}  ",
        "space_key": f"  ROOM-{position} ",
        "client_request_id": str(uuid4()),
        **overrides,
    }


def register(api, property_id, rooms, owner=1, **extra):
    return api.post(bulk_path(property_id), json={"confirmed": True, "rooms": rooms, **extra}, headers=auth(owner))


def counts(engine):
    with Session(engine) as db:
        return (
            db.scalar(select(func.count()).select_from(RentableSpace)),
            db.scalar(select(func.count()).select_from(SecurityAuditEvent)),
        )


def conflict(response, code, indices):
    assert response.status_code == 409, response.text
    assert response.headers["cache-control"] == "private, no-store"
    detail = response.json()["detail"]
    assert detail["code"] == "bulk_registration_conflict"
    assert [(issue["code"], issue["item_indices"]) for issue in detail["issues"]] == [(code, indices)]
    assert detail["issues"][0]["message"]


@pytest.mark.parametrize("size", [1, 3, MAX_BULK_ROOMS])
def test_bulk_creates_independent_rooms_and_audits_only(api, inventory_engine, size):
    parent = post_property(api)
    inputs = [declaration(i) for i in range(size)]
    response = register(api, parent, inputs)
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "private, no-store"
    payload = response.json()
    assert (payload["property_id"], payload["requested_count"], payload["created_count"], payload["replayed_count"]) == (
        parent, size, size, 0,
    )
    ids = {room["rentable_space_id"] for room in payload["rooms"]}
    assert len(ids) == size
    assert [room["name"] for room in payload["rooms"]] == [f"Fixture room {i}" for i in range(size)]
    assert [room["space_key"] for room in payload["rooms"]] == [f"room-{i}" for i in range(size)]
    assert all(
        (room["property_id"], room["membership_state"], room["row_version"], room["listing_id"])
        == (parent, "confirmed", 1, None)
        and not {"client_request_id", "create_request_hash", "landlord_id"}.intersection(room)
        for room in payload["rooms"]
    )
    for url in (f"{PROPERTIES}/{parent}/summary", "/api/v1/users/me/inventory/summary"):
        summary = api.get(url, headers=auth()).json()
        assert summary["active_managed_spaces"] == summary["unlinked_spaces"] == summary["total_spaces"] == size
        assert summary["spaces_with_current_occupancies"] == summary["linked_spaces"] == 0
    with Session(inventory_engine) as db:
        rooms = db.scalars(select(RentableSpace)).all()
        assert all(
            item.landlord_id == item.membership_confirmed_by_user_id == 1
            and item.membership_confirmed_at is not None and item.origin == "manual"
            for item in rooms
        )
        events = db.scalars(select(SecurityAuditEvent)).all()
        assert {event.resource_id for event in events} == {str(identifier) for identifier in ids}
        assert len(events) == size
        assert all(
            (event.action_type, event.resource_type, event.actor_user_id, event.actor_role, event.outcome, event.reason)
            == ("inventory.space_created", "rentable_space", 1, "landlord", "success", None)
            for event in events
        )
        for model in (
            Listing, Vacancy, Occupancy, ContactRequest, Lead, VacancyMatchExposure,
            NotificationOutboxEvent, TrustVerificationRequest,
        ):
            assert db.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize("size", [0, MAX_BULK_ROOMS + 1])
def test_rejects_empty_and_oversized_batches(api, inventory_engine, size):
    parent = post_property(api)
    response = register(api, parent, [declaration(i) for i in range(size)])
    assert response.status_code == 422
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["detail"][0]["loc"] == ["body", "rooms"]
    assert counts(inventory_engine) == (0, 0)


@pytest.mark.parametrize(("overrides", "field"), [
    ({"name": "  \t "}, "name"), ({"name": "x" * 151}, "name"), ({"name": "foo\x00bar"}, "name"),
    ({"space_key": "room--name"}, "space_key"), ({"space_key": "Róom-1"}, "space_key"),
    ({"space_key": "x" * 65}, "space_key"), ({"client_request_id": "not-a-uuid"}, "client_request_id"),
    ({"landlord_id": 2}, "landlord_id"), ({"archived_at": "2026-12-07"}, "archived_at"),
    ({"property_id": 42}, "property_id"), ({"membership_state": "confirmed"}, "membership_state"),
    ({"listing_id": 42}, "listing_id"), ({"confirmed": True}, "confirmed"),
    ({"kind": "bed"}, "kind"),
])
def test_bad_room_identifies_input_position_without_echoing_values(api, inventory_engine, overrides, field):
    parent = post_property(api)
    response = register(api, parent, [declaration(0), declaration(1, **overrides)])
    assert response.status_code == 422
    issue = response.json()["detail"][0]
    assert issue["loc"] == ["body", "rooms", 1, field]
    assert "input" not in issue
    assert response.headers["cache-control"] == "private, no-store"
    assert counts(inventory_engine) == (0, 0)


def test_openapi_exposes_the_bounded_batch_and_replay_contract(api):
    spec = api.get("/openapi.json").json()
    operation = spec["paths"][bulk_path("{property_id}")]["post"]
    assert {"200", "201", "422"}.issubset(operation["responses"])
    request_schema = spec["components"]["schemas"]["BulkRoomRegistration"]
    assert request_schema["required"] == ["confirmed", "rooms"]
    assert request_schema["properties"]["rooms"]["minItems"] == 1
    assert request_schema["properties"]["rooms"]["maxItems"] == MAX_BULK_ROOMS
    item_schema = spec["components"]["schemas"]["RentableSpaceDeclaration"]
    assert set(item_schema["required"]) == {"name", "space_key", "client_request_id"}


def test_requires_exact_affirmative_confirmation_and_forbids_bulk_defaults(api, inventory_engine):
    parent = post_property(api)
    for confirmed in (False, "true", 1, None):
        response = register(api, parent, [declaration(0)], confirmed=confirmed)
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["body", "confirmed"]
    response = register(api, parent, [declaration(0)], quantity=3)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "quantity"]
    response = api.post(bulk_path(parent), json={"rooms": [declaration(0)]}, headers=auth())
    assert response.status_code == 422
    assert counts(inventory_engine) == (0, 0)


def test_duplicate_keys_and_request_ids_report_normalized_positions(api, inventory_engine):
    parent = post_property(api)
    first = declaration(0)
    second = declaration(1, space_key="room-0")
    third = declaration(2, client_request_id=first["client_request_id"])
    response = register(api, parent, [first, second, third])
    assert response.status_code == 422
    assert response.headers["cache-control"] == "private, no-store"
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_bulk_registration"
    assert [(issue["code"], issue["item_indices"]) for issue in detail["issues"]] == [
        ("duplicate_space_key", [0, 1]), ("duplicate_client_request_id", [0, 2]),
    ]
    assert counts(inventory_engine) == (0, 0)


@pytest.mark.parametrize("archived", [False, True])
def test_existing_active_and_archived_keys_are_reserved(api, inventory_engine, archived):
    parent = post_property(api)
    prior = register(api, parent, [declaration(0)]).json()["rooms"][0]["rentable_space_id"]
    if archived:
        with Session(inventory_engine) as db:
            item = db.get(RentableSpace, prior)
            item.archived_at = datetime.now(timezone.utc)
            item.archived_by_user_id = 1
            db.commit()
    conflict(register(api, parent, [declaration(1), declaration(0)]), "space_key_conflict", [1])
    assert counts(inventory_engine) == (1, 1)


def test_homogeneous_replay_follows_input_order_and_returns_current_rooms(api, inventory_engine):
    parent = post_property(api)
    rooms = [declaration(i) for i in range(3)]
    original = register(api, parent, rooms).json()["rooms"]
    edited = original[1]["rentable_space_id"]
    response = api.patch(
        f"{SPACES}/{edited}", json={"name": "Renamed fixture"},
        headers=auth(**{"If-Match": '"1"'}),
    )
    assert response.status_code == 200, response.text
    with Session(inventory_engine) as db:
        add_listing(db, edited, listing_id=100)
        db.commit()
    normalized = [{**room, "name": room["name"].strip(), "space_key": room["space_key"].strip().lower()} for room in rooms]
    replay = register(api, parent, normalized[::-1])
    assert replay.status_code == 200, replay.text
    assert replay.headers["cache-control"] == "private, no-store"
    body = replay.json()
    assert (body["requested_count"], body["created_count"], body["replayed_count"]) == (3, 0, 3)
    assert [item["rentable_space_id"] for item in body["rooms"]] == [item["rentable_space_id"] for item in original[::-1]]
    replayed_room = body["rooms"][1]
    assert (replayed_room["name"], replayed_room["row_version"], replayed_room["listing_id"]) == ("Renamed fixture", 2, 100)
    assert counts(inventory_engine) == (3, 3)


def test_owner_uuid_conflicts_mixed_batches_and_cross_owner_reuse(api, inventory_engine):
    parent = post_property(api)
    other_parent = post_property(api)
    foreign_parent = post_property(api, user_id=2)
    first, second = declaration(0), declaration(1)
    assert register(api, parent, [first]).status_code == 201
    conflict(register(api, parent, [second, first]), "mixed_replay", [1])
    conflict(register(api, parent, [second, {**first, "name": "Different name"}]), "client_request_id_conflict", [1])
    conflict(register(api, other_parent, [second, first]), "client_request_id_conflict", [1])
    assert counts(inventory_engine) == (1, 1)
    assert register(api, foreign_parent, [first], owner=2).status_code == 201
    assert counts(inventory_engine) == (2, 2)


def test_requires_landlord_and_active_owned_parent_for_new_and_replayed_batches(api, inventory_engine):
    parent = post_property(api)
    rooms = [declaration(0)]
    payload = {"confirmed": True, "rooms": rooms}
    unauthenticated = api.post(bulk_path(parent), json=payload)
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["www-authenticate"] == "Bearer"
    assert unauthenticated.headers["cache-control"] == "private, no-store"
    forbidden = register(api, parent, rooms, owner=3)
    assert forbidden.status_code == 403
    assert forbidden.headers["cache-control"] == "private, no-store"
    foreign = register(api, parent, rooms, owner=2)
    assert (foreign.status_code, foreign.json()) == (404, {"detail": "Inventory resource not found."})
    assert foreign.headers["cache-control"] == "private, no-store"
    assert register(api, parent, rooms).status_code == 201
    with Session(inventory_engine) as db:
        item = db.get(Property, parent)
        item.archived_at = datetime.now(timezone.utc)
        item.archived_by_user_id = 1
        db.commit()
    for batch in (rooms, [declaration(1)]):
        result = register(api, parent, batch)
        assert result.status_code == 409
        assert result.headers["cache-control"] == "private, no-store"
    assert counts(inventory_engine) == (1, 1)


def test_single_room_and_bulk_share_the_same_idempotency_digest(api, inventory_engine):
    parent = post_property(api)
    first, second = declaration(0), declaration(1)
    single_url = f"{PROPERTIES}/{parent}/rentable-spaces"
    created = api.post(single_url, json={"confirmed": True, **first}, headers=auth())
    assert created.status_code == 201
    replay = register(api, parent, [first])
    assert replay.status_code == 200 and replay.json()["rooms"] == [created.json()]
    assert counts(inventory_engine) == (1, 0)
    bulk = register(api, parent, [second])
    single_replay = api.post(single_url, json={"confirmed": True, **second}, headers=auth())
    assert single_replay.status_code == 200
    assert single_replay.json() == bulk.json()["rooms"][0]
    collision = api.post(single_url, json=space_input(space_key="room-1"), headers=auth())
    assert collision.status_code == 409
    assert counts(inventory_engine) == (2, 1)


def test_late_audit_failure_rolls_back_all_new_rooms_and_audits(api, inventory_engine):
    parent = post_property(api)
    committed = declaration(0)
    assert register(api, parent, [committed]).status_code == 201
    inserted = []

    def fail_after_audit(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.startswith("INSERT INTO "):
            inserted.append(statement)
        if statement.startswith("INSERT INTO security_audit_events"):
            raise SQLAlchemyError("Synthetic late audit failure")

    event.listen(inventory_engine, "after_cursor_execute", fail_after_audit)
    batch = [declaration(1), declaration(2)]
    try:
        response = register(api, parent, batch)
    finally:
        event.remove(inventory_engine, "after_cursor_execute", fail_after_audit)
    assert response.status_code == 503 and "Synthetic" not in response.text
    assert sum(statement.startswith("INSERT INTO rentable_spaces") for statement in inserted) == 2
    assert any(statement.startswith("INSERT INTO security_audit_events") for statement in inserted)
    assert counts(inventory_engine) == (1, 1)
    assert register(api, parent, [committed]).status_code == 200
    assert register(api, parent, batch).status_code == 201
    assert counts(inventory_engine) == (3, 3)


@pytest.mark.parametrize("replay", [False, True])
def test_rechecks_the_winner_after_a_native_unique_collision(api, inventory_engine, monkeypatch, replay):
    parent = post_property(api)
    committed = declaration(0)
    assert register(api, parent, [committed]).status_code == 201
    with Session(inventory_engine) as db:
        service = InventoryService(db)
        preflight = service._bulk_replay_or_validate
        calls = []

        def simulate_stale_preflight(*args):
            calls.append(args)
            if len(calls) > 1:
                return preflight(*args)
            return None

        monkeypatch.setattr(service, "_bulk_replay_or_validate", simulate_stale_preflight)
        batch = [committed] if replay else [declaration(1), declaration(0)]
        payload = BulkRoomRegistration(confirmed=True, rooms=batch)
        if replay:
            assert service.create_spaces_bulk(1, parent, payload).replayed_count == 1
        else:
            with pytest.raises(InventoryBulkRegistrationError) as error:
                service.create_spaces_bulk(1, parent, payload)
            assert [(issue.code, issue.item_indices) for issue in error.value.issues] == [("space_key_conflict", [1])]
        assert len(calls) == 2
    assert counts(inventory_engine) == (1, 1)


@pytest.mark.parametrize("size", [1, 10, MAX_BULK_ROOMS])
def test_bounded_query_counts_and_offline_postgresql_sql(api, inventory_engine, size):
    parent = post_property(api)
    payload = BulkRoomRegistration(confirmed=True, rooms=[declaration(i) for i in range(size)])
    reads = []
    inserts = {}
    writes = []

    def capture(_conn, clauseelement, _multiparams, _params, _execution_options):
        if clauseelement.is_select:
            reads.append(clauseelement)
        elif clauseelement.is_insert:
            inserts[clauseelement.table.name] = clauseelement

    def capture_writes(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.startswith("INSERT INTO "):
            writes.append(statement.split()[2])

    event.listen(inventory_engine, "before_execute", capture)
    event.listen(inventory_engine, "before_cursor_execute", capture_writes)
    try:
        with Session(inventory_engine) as db:
            service = InventoryService(db)
            assert service.create_spaces_bulk(1, parent, payload).created_count == size
            assert len(reads) == 3  # Parent, owner UUID lookup, physical key lookup.
            assert writes.count("rentable_spaces") == writes.count("security_audit_events") == size
            sql = [str(query.compile(dialect=postgresql.dialect())) for query in reads]
            assert "FOR UPDATE OF properties" in sql[0] and "properties.landlord_id" in sql[0]
            assert "rentable_spaces.client_request_id IN" in sql[1] and "rentable_spaces.landlord_id" in sql[1]
            assert "rentable_spaces.space_key IN" in sql[2] and "rentable_spaces.property_id" in sql[2]
            assert "archived_at" not in sql[2]
            assert set(inserts) == {"rentable_spaces", "security_audit_events"}
            for table, statement in inserts.items():
                assert str(statement.compile(dialect=postgresql.dialect())).startswith(f"INSERT INTO {table} ")
            reads.clear()
            inserts.clear()
            writes.clear()
            assert service.create_spaces_bulk(1, parent, payload).replayed_count == size
            assert len(reads) == 2 and not inserts and not writes
    finally:
        event.remove(inventory_engine, "before_execute", capture)
        event.remove(inventory_engine, "before_cursor_execute", capture_writes)

