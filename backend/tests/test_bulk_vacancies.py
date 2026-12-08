from copy import deepcopy
from datetime import datetime, timedelta, timezone
from importlib import import_module
from io import StringIO
from time import perf_counter
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import event, func, inspect, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.schema import CreateIndex
from sqlalchemy.orm import Session

from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.report import Report
from app.models.security_audit import SecurityAuditEvent
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_creation_batch import VacancyCreationBatchReceipt
from app.schemas.vacancy_batch import BulkVacancyRequest
from app.services.listing_draft_batch_service import batch_property_query, batch_room_lock_query
from app.services.rental_state_token import BUSINESS_ZONE
from app.services.vacancy_batch_service import VacancyBatchError, VacancyBatchService, batch_listing_lock_query
from app.services.vacancy_service import VacancyService

from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property, seed_provisional
from test_inventory_lifecycle import add_enquiry, add_lead, add_listing, add_vacancy, snapshot
from test_inventory_listing_integration import create_space
from test_listing_draft_batch_migration import apply, connection as migration_connection


def path(property_id):
    return f"{PROPERTIES}/{property_id}/vacancies/bulk"


def seed(api, engine, count=1, *, owner=1, legacy=False):
    property_id = post_property(api, owner)
    room_ids = [create_space(api, property_id, owner=owner, name=f"Room {i + 1}", space_key=f"room-{i + 1}")
                for i in range(count)]
    with Session(engine) as db:
        base = (db.scalar(select(func.max(Listing.listing_id))) or 99) + 1
        for i, room_id in enumerate(room_ids):
            listing = add_listing(db, listing_id=base + i, status="active")
            listing.landlord_id = owner
            listing.rentable_space_id = room_id
            db.add(ListingModeration(moderation_id=base + i, listing_id=listing.listing_id, admin_id=3, decision="approved"))
            if not legacy:
                add_vacancy(db, listing.listing_id, status="cancelled")
        db.commit()
    return property_id, room_ids


def preview(api, property_id, *, owner=1, **options):
    response = api.get(SPACES, headers=auth(owner), params={
        "property_id": property_id, "vacancy_preparation": "true", **options,
    })
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    return [room["vacancy_preparation"] for room in response.json()["items"]]


def payload(facts, *, today=None):
    today = today or datetime.now(BUSINESS_ZONE).date()
    return {
        "client_request_id": str(uuid4()),
        "confirmed": True,
        "defaults": {"availability_date": today.isoformat(), "monthly_rent": "3500.10"},
        "targets": [{
            "rentable_space_id": item["rentable_space_id"], "listing_id": item["listing_id"],
            "expected_room_version": item["room_version"], "expected_rental_state": item["reviewed_rental_state"],
        } for item in facts],
    }


def submit(api, property_id, request, owner=1):
    return api.post(path(property_id), headers=auth(owner), json=request)


def codes(response):
    return {item["code"] for item in response.json()["detail"]["issues"]}


def test_ordered_creation_exact_replay_and_side_effects(api, inventory_engine):
    property_id, rooms = seed(api, inventory_engine, 2)
    facts = preview(api, property_id)
    request = payload(list(reversed(facts)))
    request["targets"][1]["overrides"] = {"monthly_rent": "4150.2"}
    with Session(inventory_engine) as db:
        original = snapshot(db, (Occupancy, Listing, NotificationOutboxEvent))

    response = submit(api, property_id, request)
    assert response.status_code == 201, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    result = response.json()
    assert [entry["rentable_space_id"] for entry in result["vacancies"]] == rooms[::-1]
    assert len({entry["vacancy_id"] for entry in result["vacancies"]}) == 2
    with Session(inventory_engine) as db:
        assert snapshot(db, (Occupancy, Listing, NotificationOutboxEvent)) == original
        assert db.scalar(select(func.count()).select_from(VacancyCreationBatchReceipt)) == 1
        assert db.scalar(select(func.count()).select_from(VacancyLifecycleEvent)) == 2
        assert db.scalar(select(func.count()).select_from(SecurityAuditEvent)
                         .where(SecurityAuditEvent.action_type == "vacancy.created")) == 2
        first, second = [db.get(Vacancy, entry["vacancy_id"]) for entry in result["vacancies"]]
        assert format(first.monthly_rent, ".2f") == "3500.10"
        assert format(second.monthly_rent, ".2f") == "4150.20"
        VacancyService(db).cancel(first.vacancy_id, 1)
        db.get(Property, property_id).archived_at = datetime.now()
        db.get(Property, property_id).archived_by_user_id = 1
        db.commit()
        later = datetime.now(timezone.utc) + timedelta(days=1)
        replay = VacancyBatchService(db).create(1, property_id, BulkVacancyRequest.model_validate(request), now=later)
        assert replay.outcome == "replayed"
        assert replay.created_count == 0

    equivalent = deepcopy(request)
    equivalent["defaults"]["monthly_rent"] = "4150.20"
    equivalent["targets"][0]["overrides"] = {"monthly_rent": "3500.1"}
    equivalent["targets"][1].pop("overrides")
    replay = submit(api, property_id, equivalent)
    assert replay.status_code == 200, replay.text
    assert replay.json()["vacancies"] == result["vacancies"]
    request["targets"].reverse()
    assert submit(api, property_id, request).json()["detail"]["code"] == "request_identity_conflict"
    assert submit(api, property_id + 999, request).json()["detail"]["code"] == "request_identity_conflict"


@pytest.mark.parametrize("case", ["empty", "oversized", "rooms", "listings", "decimal", "date", "past", "extra", "confirm"])
def test_validation_is_structured_and_does_not_echo_inputs(api, inventory_engine, case):
    property_id, _ = seed(api, inventory_engine, 2)
    request = payload(preview(api, property_id))
    targets = request["targets"]
    if case == "empty":
        request["targets"] = []
    elif case == "oversized":
        request["targets"] = targets * 6
    elif case in {"rooms", "listings"}:
        key = "rentable_space_id" if case == "rooms" else "listing_id"
        targets[1][key] = targets[0][key]
    elif case == "decimal":
        request["defaults"]["monthly_rent"] = "123456789.12"
    elif case == "date":
        request["defaults"]["availability_date"] += "T00:00:00Z"
    elif case == "past":
        request["defaults"]["availability_date"] = "2020-01-01"
    elif case == "confirm":
        request["confirmed"] = "true"
    else:
        targets[1]["private-secret"] = "private-secret"
    response = submit(api, property_id, request)
    assert response.status_code == 422, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["detail"]["code"] == "invalid_vacancy_batch"
    assert "private-secret" not in response.text
    assert targets[0]["expected_rental_state"] not in response.text


def test_database_error_during_authentication_is_private(api, inventory_engine, monkeypatch):
    from app.api.dependencies import UserRepository

    property_id, _ = seed(api, inventory_engine)
    request = payload(preview(api, property_id))

    def fail(*args):
        raise SQLAlchemyError("private database failure details")

    monkeypatch.setattr(UserRepository, "get_by_id", fail)
    response = submit(api, property_id, request)
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "private database failure details" not in response.text


def test_access_and_default_projection(api, inventory_engine):
    property_id, _ = seed(api, inventory_engine, 2)
    ordinary = api.get(SPACES, params={"property_id": property_id}, headers=auth())
    assert "vacancy_preparation" not in ordinary.json()["items"][0]
    request = payload(preview(api, property_id))
    assert api.post(path(property_id), json=request).status_code == 401
    assert submit(api, property_id, request, 3).status_code == 403
    foreign_property = post_property(api, 2)
    foreign_room = create_space(api, foreign_property, owner=2)
    request["targets"][1]["rentable_space_id"] = foreign_room
    response = submit(api, property_id, request)
    assert response.status_code == 404
    assert response.json() == {"detail": "Inventory resource not found."}


@pytest.mark.parametrize("condition, reason", [
    ("legacy", "legacy_visibility_impact"), ("archived", "archived_room"),
    ("restored", "moderation_restriction"), ("withdrawn", "moderation_restriction"),
    ("upcoming", "active_vacancy_exists"), ("open", "active_vacancy_exists"),
    ("paused", "active_vacancy_exists"), ("missing", "unknown_occupancy"),
    ("pending", "unresolved_rental_workflow"), ("lead", "unresolved_rental_workflow"),
    ("dispute", "unresolved_rental_workflow"), ("reserved", "contradictory_rental_state"),
    ("unconfirmed", "unknown_occupancy"),
])
def test_blocked_preparation(api, inventory_engine, condition, reason):
    property_id, rooms = seed(api, inventory_engine, legacy=condition == "legacy")
    with Session(inventory_engine) as db:
        listing = db.get(Listing, 100)
        if condition == "archived":
            room = db.get(RentableSpace, rooms[0])
            room.archived_at, room.archived_by_user_id = datetime.now(), 1
        elif condition == "restored":
            db.add(ListingModeration(moderation_id=101, listing_id=100, admin_id=3, decision="restored"))
        elif condition == "withdrawn":
            listing.status = "closed"
        elif condition in {"upcoming", "open", "paused"}:
            vacancy = add_vacancy(db, status=condition)
            vacancy.expires_at = datetime.combine(vacancy.availability_date, datetime.min.time())
        elif condition == "missing":
            add_vacancy(db)
        elif condition == "pending":
            add_enquiry(db, status="pending")
        elif condition == "lead":
            add_lead(db, add_enquiry(db), stage="INTERESTED")
        elif condition == "dispute":
            lead = add_lead(db, add_enquiry(db))
            db.add(Report(lead_id=lead.lead_id, tenant_id=3, reason="inaccurate_info", status="under_review"))
        elif condition == "reserved":
            listing.availability_status = "reserved"
        elif condition == "unconfirmed":
            listing.availability_status = "occupied"
        db.commit()
    fact = preview(api, property_id)[0]
    assert not fact["eligible"]
    assert reason in fact["reasons"]
    response = submit(api, property_id, payload([fact]))
    assert response.status_code == 409, response.text
    assert reason in codes(response)


@pytest.mark.parametrize("condition", ["same_day", "early", "open_ended", "future", "overlap"])
def test_recorded_occupancy_exclusive_boundary(api, inventory_engine, condition):
    property_id, _ = seed(api, inventory_engine)
    day = datetime.now(BUSINESS_ZONE).date()
    end = day if condition == "same_day" else day + timedelta(days=2)
    with Session(inventory_engine) as db:
        listing = db.get(Listing, 100)
        listing.availability_status = "occupied"
        starts = [day - timedelta(days=5)]
        if condition == "future":
            starts = [day + timedelta(days=1)]
        elif condition == "overlap":
            starts.append(day - timedelta(days=3))
        for start in starts:
            vacancy = add_vacancy(db)
            vacancy.availability_date = start
            db.add(Occupancy(
                vacancy_id=vacancy.vacancy_id, listing_id=100, tenant_id=3, move_in_date=start,
                move_out_date=None if condition == "open_ended" else end, monthly_rent=3500,
            ))
        db.commit()
        original = snapshot(db, (Occupancy,))
    fact = preview(api, property_id)[0]
    response = submit(api, property_id, payload([fact], today=day))
    if condition == "same_day":
        assert fact["current_occupancy"] is False
        assert response.status_code == 201, response.text
    else:
        assert response.status_code == 409, response.text
        reason = {"early": "occupancy_overlap", "overlap": "occupancy_overlap",
                  "future": "future_occupancy", "open_ended": "unknown_occupancy"}
        assert reason[condition] in codes(response)
    with Session(inventory_engine) as db:
        assert snapshot(db, (Occupancy,)) == original


@pytest.mark.parametrize("mode", ["tampered", "expired", "rollover", "moderation", "vacancy_cycle", "workflow", "occupancy"])
def test_tokens_recheck_relevant_state_without_room_version_change(api, inventory_engine, mode):
    property_id, room_ids = seed(api, inventory_engine)
    now = datetime.now(timezone.utc).replace(hour=21, minute=55, second=0, microsecond=0)
    if mode == "expired":
        now -= timedelta(hours=4)
    with Session(inventory_engine) as db:
        service = VacancyBatchService(db)
        review = service.preview(1, room_ids, now=now)[room_ids[0]].model_dump()
        db.rollback()
        request = payload([review], today=now.astimezone(BUSINESS_ZONE).date() + timedelta(days=1))
        if mode == "tampered":
            token = request["targets"][0]["expected_rental_state"]
            request["targets"][0]["expected_rental_state"] = token[:-8] + "XXXXXXXX"
        elif mode == "moderation":
            db.add(ListingModeration(moderation_id=101, listing_id=100, admin_id=3, decision="approved"))
            db.commit()
        elif mode == "vacancy_cycle":
            from app.schemas.vacancy import VacancyCreateRequest
            vacancy = VacancyService(db).create(100, 1, VacancyCreateRequest(
                availability_date=now.astimezone(BUSINESS_ZONE).date() + timedelta(days=2), monthly_rent=3200,
            ), today=now.astimezone(BUSINESS_ZONE).date())
            VacancyService(db).cancel(vacancy.vacancy_id, 1)
        elif mode == "workflow":
            add_enquiry(db, status="pending")
            db.commit()
        elif mode == "occupancy":
            vacancy = add_vacancy(db)
            start = now.astimezone(BUSINESS_ZONE).date() - timedelta(days=2)
            vacancy.availability_date = start
            db.add(Occupancy(vacancy_id=vacancy.vacancy_id, listing_id=100, tenant_id=3,
                             move_in_date=start, move_out_date=start + timedelta(days=1), monthly_rent=3500))
            db.commit()
        elapsed = {"expired": 30, "rollover": 10}.get(mode, 1)
        with pytest.raises(VacancyBatchError) as failure:
            service.create(1, property_id, BulkVacancyRequest.model_validate(request), now=now + timedelta(minutes=elapsed))
        assert db.get(RentableSpace, room_ids[0]).row_version == review["room_version"]
        assert ("expired_preview" if mode == "expired" else "stale_rental_state") in {
            issue.code for issue in failure.value.issues
        }


@pytest.mark.parametrize("stage", ["vacancy", "event", "audit", "receipt"])
def test_late_failure_rolls_back_whole_batch(api, inventory_engine, stage):
    property_id, _ = seed(api, inventory_engine, 2)
    request = payload(preview(api, property_id))
    models = (Vacancy, VacancyLifecycleEvent, SecurityAuditEvent, VacancyCreationBatchReceipt, Occupancy, NotificationOutboxEvent)
    model = {"vacancy": Vacancy, "event": VacancyLifecycleEvent, "audit": SecurityAuditEvent,
             "receipt": VacancyCreationBatchReceipt}[stage]
    attempts = 0

    def fail(*args):
        nonlocal attempts
        attempts += 1
        if stage == "receipt" or attempts == 2:
            raise SQLAlchemyError("Synthetic staging failure")

    with Session(inventory_engine) as db:
        before = snapshot(db, models)
    event.listen(model, "before_insert", fail)
    try:
        response = submit(api, property_id, request)
        assert response.status_code == 503, response.text
    finally:
        event.remove(model, "before_insert", fail)
    with Session(inventory_engine) as db:
        assert snapshot(db, models) == before
    assert submit(api, property_id, request).status_code == 201


@pytest.mark.parametrize("size", [1, 5, 10])
def test_bounded_queries_and_transaction_timings(api, inventory_engine, size):
    property_id, room_ids = seed(api, inventory_engine, size)
    now = datetime.now(timezone.utc)
    statements = []

    def record(_conn, _cursor, statement, _params, _context, _many):
        statements.append(statement)

    event.listen(inventory_engine, "before_cursor_execute", record)
    try:
        assert len(preview(api, property_id)) == size
        page_statements = len(statements)
        assert page_statements <= 6
        statements.clear()
        with Session(inventory_engine) as db:
            service = VacancyBatchService(db)
            started = perf_counter()
            facts = service.preview(1, room_ids, now=now)
            preview_ms = (perf_counter() - started) * 1000
            assert len(statements) == 2
            statements.clear()
            request = BulkVacancyRequest.model_validate(payload([facts[i].model_dump() for i in room_ids]))
            started = perf_counter()
            result = service.create(1, property_id, request, now=now)
            transaction_ms = (perf_counter() - started) * 1000
            assert result.created_count == size
            print(f"vacancy-batch size={size} owner_page_sql={page_statements} preview_sql=2 preview_ms={preview_ms:.2f} "
                  f"transaction_sql={len(statements)} transaction_ms={transaction_ms:.2f}")
            assert len(statements) <= 13 + 3 * size
    finally:
        event.remove(inventory_engine, "before_cursor_execute", record)


def test_receipt_uuids_are_owner_scoped_and_tokens_are_not(api, inventory_engine):
    first, _ = seed(api, inventory_engine)
    second, _ = seed(api, inventory_engine, owner=2)
    first_request = payload(preview(api, first))
    second_request = payload(preview(api, second, owner=2))
    second_request["client_request_id"] = first_request["client_request_id"]
    wrong_token = deepcopy(second_request)
    wrong_token["targets"][0]["expected_rental_state"] = first_request["targets"][0]["expected_rental_state"]
    response = submit(api, second, wrong_token, owner=2)
    assert response.status_code == 409
    assert "stale_rental_state" in codes(response)
    assert submit(api, first, first_request).status_code == 201
    assert submit(api, second, second_request, owner=2).status_code == 201


def test_receipt_upgrade_constraints_and_guarded_downgrade(migration_connection):
    migration = import_module("migrations.versions.20261208_01_vacancy_creation_batch_receipts")
    db = migration_connection
    apply(db, migration.upgrade)
    table = "vacancy_creation_batch_receipts"
    assert inspect(db).get_pk_constraint(table)["constrained_columns"] == ["landlord_id", "client_request_id"]
    statement = f"INSERT INTO {table} (landlord_id, property_id, client_request_id, request_digest, digest_version, result) VALUES (?, ?, ?, ?, ?, ?)"
    request_id = uuid4().hex
    result = '[{"rentable_space_id":1,"listing_id":2,"vacancy_id":3,"initial_status":"upcoming"}]'
    for owner, property_id, digest, mappings in [
        (2, 11, bytes(32), result), (1, 11, bytes(31), result), (1, 11, bytes(32), "[]"),
        (1, 11, bytes(32), "[" + ",".join("{}" for _ in range(11)) + "]"),
    ]:
        with pytest.raises(IntegrityError):
            db.exec_driver_sql(statement, (owner, property_id, request_id, digest, 1, mappings))
        db.rollback()
    db.exec_driver_sql(statement, (1, 11, request_id, bytes(32), 1, result))
    db.commit()
    with pytest.raises(IntegrityError, match="receipts are immutable"):
        db.exec_driver_sql(f"UPDATE {table} SET result = '[{{}}]'")
    db.rollback()
    with pytest.raises(RuntimeError, match="vacancy creation batch receipts exist"):
        apply(db, migration.downgrade)
    db.rollback()
    assert db.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 1
    db.exec_driver_sql(f"DELETE FROM {table}")
    db.commit()
    apply(db, migration.downgrade)
    assert not inspect(db).has_table(table)
    assert db.exec_driver_sql("SELECT listing_id FROM listings").all() == [(19,)]


def test_provisional_and_incorrect_association_conflicts_are_owner_safe(api, inventory_engine):
    property_id, _ = seed(api, inventory_engine, 2)
    facts = preview(api, property_id)
    wrong = payload([facts[0]])
    wrong["targets"][0]["listing_id"] = facts[1]["listing_id"]
    response = submit(api, property_id, wrong)
    assert response.status_code == 409
    assert "incorrect_canonical_association" in codes(response)
    wrong["targets"][0]["rentable_space_id"] = seed_provisional(inventory_engine)
    response = submit(api, property_id, wrong)
    assert "provisional_room" in codes(response)


def test_opt_in_discloses_only_bounded_facts_and_uses_the_same_business_day(api, inventory_engine, monkeypatch):
    from app.api.v1.endpoints import inventory

    fixed = datetime(2030, 1, 1, 22, 1, tzinfo=timezone.utc)

    class FixedDateTime:
        @staticmethod
        def now(tz):
            return fixed.astimezone(tz)

    property_id, _ = seed(api, inventory_engine)
    monkeypatch.setattr(inventory, "datetime", FixedDateTime)
    response = api.get(SPACES, params={"property_id": property_id, "vacancy_preparation": "true"}, headers=auth())
    assert response.status_code == 200, response.text
    room = response.json()["items"][0]
    facts = room["vacancy_preparation"]
    assert facts["as_of_date"] == room["rental_state"]["as_of_date"] == "2030-01-02"
    assert set(facts) == {
        "rentable_space_id", "listing_id", "room_version", "as_of_date", "eligible", "reasons",
        "publication_gate", "active_vacancy", "current_occupancy", "future_occupancy",
        "earliest_availability_date", "legacy_visibility_impact", "reviewed_rental_state",
    }
    assert len(facts["reviewed_rental_state"]) <= 512
    assert "tenant_id" not in response.text and "address" not in response.text


def test_receipt_postgresql_ddl_and_locking_compile_offline():
    migration = import_module("migrations.versions.20261208_01_vacancy_creation_batch_receipts")
    assert migration.down_revision == "20261207_02"
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        migration.upgrade()
        with pytest.raises(RuntimeError, match="live emptiness check"):
            migration.downgrade()
    ddl = output.getvalue()
    assert all(fragment in ddl for fragment in ("UUID", "JSONB", "BYTEA", "length(request_digest) = 32",
                                                 "FOREIGN KEY(property_id, landlord_id)", "BEFORE UPDATE"))
    dialect = postgresql.dialect()
    active_index = next(index for index in Vacancy.__table__.indexes if index.name == "vacancies_one_active_per_listing_idx")
    assert "WHERE status IN ('upcoming', 'open', 'paused')" in str(CreateIndex(active_index).compile(dialect=dialect))
    for statement, table in [
        (batch_property_query(1, 2), "properties"),
        (batch_room_lock_query(1, 2, [4, 3]), "rentable_spaces"),
        (batch_listing_lock_query(1, [4, 3], [9, 8]), "listings"),
    ]:
        sql = str(statement.compile(dialect=dialect))
        assert f"FOR UPDATE OF {table}" in sql
        if table != "properties":
            assert "ORDER BY" in sql
