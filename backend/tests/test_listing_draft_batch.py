import json
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.abuse_indicator import AbuseIndicator
from app.models.amenity import Amenity
from app.models.contact_request import ContactRequest
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead
from app.models.listing import Listing, ListingPhoto
from app.models.listing_draft_batch import ListingDraftBatchReceipt
from app.models.listing_moderation import ListingModeration
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.security_audit import SecurityAuditEvent
from app.models.trust_verification import TrustVerificationRequest
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.listing_draft_batch import MAX_BULK_DRAFTS
from app.schemas.vacancy import VacancyCreateRequest
from app.services.vacancy_service import VacancyService
from app.services.abuse_monitoring_service import AbuseMonitoringService
from app.services.landlord_listing_service import LandlordListingService
from app.services.listing_draft_batch_service import (
    ListingDraftBatchService, batch_property_query, batch_room_lock_query,
)

from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property, seed_provisional
from test_inventory_listing_integration import DAY, create_advert, create_space, sqlite_legacy_identities


def batch_path(property_id):
    return f"{PROPERTIES}/{property_id}/listing-drafts/bulk"


def target(room_id, name="Independent advertisement", **details):
    return {
        "rentable_space_id": room_id, "expected_room_version": 1,
        "details": {"title": name, "area_id": 1, "address": "Synthetic advertised address", "date_available": "2027-01-10", **details},
    }


def payload(*targets, **changes):
    return {
        "client_request_id": str(uuid4()), "confirmed": True,
        "defaults": {"description": "Synthetic public description", "room_type": "single_room",
                     "monthly_rent": "3200.00", "deposit_amount": "1600.00", "amenities": []},
        "targets": list(targets), **changes,
    }


def create_rooms(api, parent, count, owner=1):
    return [create_space(api, parent, owner=owner, space_key=f"room-{i}") for i in range(count)]


def request(api, parent, body, owner=1):
    response = api.post(batch_path(parent), json=body, headers=auth(owner) if owner is not None else {})
    assert response.headers["cache-control"] == "private, no-store"
    return response


def conflict(response, code, indices):
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "draft_batch_conflict"
    assert [(item["code"], item["item_indices"]) for item in response.json()["detail"]["issues"]] == [(code, indices)]


def effects(engine):
    with Session(engine) as db:
        return (
            db.scalars(select(RentableSpace.row_version).order_by(RentableSpace.rentable_space_id)).all(),
            *(db.scalar(select(func.count()).select_from(model)) for model in (
                Listing, ListingDraftBatchReceipt, SecurityAuditEvent, AbuseIndicator, ListingPhoto,
                Vacancy, Occupancy, ContactRequest, Lead, VacancyMatchExposure, NotificationOutboxEvent,
                ListingModeration, TrustVerificationRequest,
            )),
        )


@pytest.mark.parametrize("size", [1, MAX_BULK_DRAFTS])
def test_atomic_batch_maps_independent_drafts_and_existing_audits(api, inventory_engine, size):
    parent = post_property(api)
    rooms = list(reversed(create_rooms(api, parent, size)))
    body = payload(*(target(room, f"Advertisement {i}") for i, room in enumerate(rooms)))
    response = request(api, parent, body)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["property_id"] == parent and result["client_request_id"] == body["client_request_id"]
    assert result["outcome"] == "created"
    assert (result["requested_count"], result["created_count"], result["replayed_count"]) == (size, size, 0)
    assert [draft["rentable_space_id"] for draft in result["drafts"]] == rooms
    assert all(draft["initial_status"] == "draft" for draft in result["drafts"])
    assert len({draft["listing_id"] for draft in result["drafts"]}) == size
    with Session(inventory_engine) as db:
        for mapping in result["drafts"]:
            space = db.get(RentableSpace, mapping["rentable_space_id"])
            listing = db.get(Listing, mapping["listing_id"])
            assert space.row_version == 2
            assert (listing.rentable_space_id, listing.landlord_id, listing.status, listing.availability_status) == (
                space.rentable_space_id, 1, "draft", "available",
            )
        actions = db.scalars(select(SecurityAuditEvent.action_type)).all()
        assert actions.count("listing.created") == actions.count("inventory.listing_linked") == size
        receipt = db.scalars(select(ListingDraftBatchReceipt)).one()
        assert len(receipt.request_digest) == 32 and receipt.digest_version == 1
        assert receipt.result == [
            {key: mapping[key] for key in ("rentable_space_id", "listing_id")} for mapping in result["drafts"]
        ]
    assert effects(inventory_engine)[5:] == (0,) * 9


def test_overrides_and_normalized_replay_preserve_zero_deposit_and_empty_amenities(api, inventory_engine):
    parent = post_property(api)
    first, second = create_rooms(api, parent, 2)
    with Session(inventory_engine) as db:
        db.add_all([Amenity(amenity_id=1, name="Laundry"), Amenity(amenity_id=2, name="Wi-Fi")])
        db.commit()
    body = payload(target(first), target(second, deposit_amount="0.00", amenities=[], monthly_rent="3000",
                                         latitude=-26.1, longitude=28.2))
    body["defaults"]["amenities"] = ["Wi-Fi", "Laundry"]
    original = request(api, parent, body)
    assert original.status_code == 201, original.text
    with Session(inventory_engine) as db:
        first_ad, second_ad = (db.get(Listing, item["listing_id"]) for item in original.json()["drafts"])
        assert first_ad.amenity_names == ["Laundry", "Wi-Fi"]
        assert first_ad.deposit_amount == 1600 and first_ad.monthly_rent == 3200
        assert second_ad.amenity_names == [] and second_ad.deposit_amount == 0 and second_ad.monthly_rent == 3000
        assert (second_ad.latitude, second_ad.longitude) == (-26.1, 28.2)
    before = effects(inventory_engine)
    body["defaults"]["amenities"] = ["Laundry", "Wi-Fi", "Laundry"]
    body["defaults"]["monthly_rent"] = 3200
    body["targets"][1]["details"]["deposit_amount"] = "-0"
    body["targets"][0]["details"]["title"] = "  Independent advertisement "
    replay = request(api, parent, body)
    assert replay.status_code == 200, replay.text
    assert replay.json() == {**original.json(), "outcome": "replayed", "created_count": 0, "replayed_count": 2}
    assert effects(inventory_engine) == before


@pytest.mark.parametrize("size", [0, MAX_BULK_DRAFTS + 1])
def test_batch_bounds(api, size):
    parent = post_property(api)
    result = request(api, parent, payload(*(target(i + 1) for i in range(size))))
    assert result.status_code == 422
    assert result.json()["detail"]["code"] == "invalid_draft_batch"


@pytest.mark.parametrize("case", ["missing_effective", "coordinates", "decimal", "wrong_amenity", "absent_amenity", "null",
                                  "area", "nul", "unpaired_surrogate", "source_field", "raw_key", "confirmation", "duplicate"])
def test_validation_is_private_and_atomic(api, inventory_engine, case):
    parent = post_property(api)
    first, second = create_rooms(api, parent, 2)
    body = payload(target(first), target(second))
    details = body["targets"][1]["details"]
    if case == "missing_effective":
        body["defaults"].pop("description")
        body["targets"][0]["details"]["description"] = "Synthetic public description"
    elif case == "coordinates":
        details.update(latitude=12, longitude=30, google_place_id="Private marker")
    elif case == "decimal":
        details["deposit_amount"] = "2.123"
    elif case == "wrong_amenity":
        details["amenities"] = ["Private marker"]
    elif case == "absent_amenity":
        details["amenities"] = ["Wi-Fi"]
    elif case == "null":
        details["description"] = None
    elif case == "area":
        details["area_id"] = 9999
    elif case == "nul":
        details["description"] = "Private marker\x00"
    elif case == "unpaired_surrogate":
        details["description"] = "Private marker\ud800"
        # HTTPX's JSON encoder requires valid Unicode before it can send the body.
        response = api.post(batch_path(parent), content=json.dumps(body),
                            headers=auth(**{"Content-Type": "application/json"}))
        assert response.status_code == 422 and "Private marker" not in response.text
        return
    elif case == "source_field":
        details["source_listing_id"] = "Private marker"
    elif case == "raw_key":
        details["Private marker"] = "Private marker"
    elif case == "confirmation":
        body["confirmed"] = 1
    elif case == "duplicate":
        body["targets"][1]["rentable_space_id"] = first
    before = effects(inventory_engine)
    response = request(api, parent, body)
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "invalid_draft_batch"
    assert "Private marker" not in response.text
    if case == "duplicate":
        assert response.json()["detail"]["issues"] == [
            {"code": "duplicate_target", "item_indices": [0, 1], "field": "rentable_space_id"},
        ]
    assert effects(inventory_engine) == before


def test_auth_and_mixed_foreign_targets_do_not_disclose_positions(api, inventory_engine):
    ours = post_property(api)
    theirs = post_property(api, 2)
    first = create_rooms(api, ours, 1)[0]
    foreign = create_rooms(api, theirs, 1, owner=2)[0]
    before = effects(inventory_engine)
    assert request(api, ours, payload(target(first)), owner=None).status_code == 401
    assert request(api, ours, payload(target(first)), owner=3).status_code == 403
    for parent, targets in ((theirs, [foreign]), (ours, [first, foreign]), (ours, [first, 9_000_000])):
        response = request(api, parent, payload(*(target(room) for room in targets)))
        assert response.status_code == 404
        assert response.json() == {"detail": "Inventory resource not found."}
    assert effects(inventory_engine) == before


@pytest.mark.parametrize("state", ["archived_property", "archived_room", "provisional_room", "wrong_property",
                                  "stale_room_version", "canonical_listing_exists"])
def test_authorized_target_conflicts(api, inventory_engine, state):
    parent = post_property(api)
    first, second = create_rooms(api, parent, 2)
    if state == "wrong_property":
        second = create_rooms(api, post_property(api), 1)[0]
    elif state == "provisional_room":
        second = seed_provisional(inventory_engine)
    elif state == "canonical_listing_exists":
        create_advert(api, rentable_space_id=second)
    else:
        with Session(inventory_engine) as db:
            if state == "stale_room_version":
                db.get(RentableSpace, second).name = "Changed room"
            else:
                row = db.get(Property, parent) if state == "archived_property" else db.get(RentableSpace, second)
                row.archived_at = datetime.now(timezone.utc)
                row.archived_by_user_id = 1
            db.commit()
    before = effects(inventory_engine)
    response = request(api, parent, payload(target(first), target(second)))
    conflict(response, state, [] if state == "archived_property" else [1])
    assert effects(inventory_engine) == before


@pytest.mark.parametrize("change", ["details", "version", "order", "another_property"])
def test_changed_request_identity_conflicts(api, inventory_engine, change):
    parent = post_property(api)
    body = payload(*(target(room) for room in create_rooms(api, parent, 2)))
    assert request(api, parent, body).status_code == 201
    if change == "details":
        body["targets"][1]["details"]["address"] = "Changed address"
    elif change == "version":
        body["targets"][0]["expected_room_version"] = 2
    elif change == "order":
        body["targets"].reverse()
    else:
        parent = post_property(api)
        body["targets"] = [target(room) for room in create_rooms(api, parent, 1)]
    before = effects(inventory_engine)
    response = request(api, parent, body)
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "request_identity_conflict", "issues": []}}
    assert effects(inventory_engine) == before


def test_request_identity_independent_across_landlords(api):
    first, second = post_property(api), post_property(api, 2)
    body = payload(target(create_rooms(api, first, 1)[0]))
    assert request(api, first, body).status_code == 201
    body["targets"] = [target(create_rooms(api, second, 1, owner=2)[0])]
    assert request(api, second, body, owner=2).status_code == 201


def test_response_loss_and_historical_replay_after_archive(api, inventory_engine, monkeypatch):
    parent = post_property(api)
    room = create_rooms(api, parent, 1)[0]
    body = payload(target(room))
    create = ListingDraftBatchService.create

    def lost_after_commit(self, *args, **kwargs):
        result = create(self, *args, **kwargs)
        if result.outcome == "created":
            raise SQLAlchemyError("Synthetic response loss after commit")
        return result

    monkeypatch.setattr(ListingDraftBatchService, "create", lost_after_commit)
    assert request(api, parent, body).status_code == 503
    with Session(inventory_engine) as db:
        listing = db.scalars(select(Listing)).one()
        listing.status = "closed"
        for item in (db.get(Property, parent), db.get(RentableSpace, room)):
            item.archived_at = datetime.now(timezone.utc)
            item.archived_by_user_id = 1
        db.commit()
        listing_id = listing.listing_id
    before = effects(inventory_engine)
    replay = request(api, parent, body)
    assert replay.status_code == 200
    assert replay.json()["drafts"] == [{"rentable_space_id": room, "listing_id": listing_id, "initial_status": "draft"}]
    assert replay.json()["created_count"] == 0
    conflict(request(api, parent, {**body, "client_request_id": str(uuid4())}), "archived_property", [])
    assert effects(inventory_engine) == before


@pytest.mark.parametrize("fault", ["later_draft", "audit", "abuse", "receipt"])
def test_rolls_back_late_failures_including_audit_and_abuse(api, inventory_engine, monkeypatch, fault):
    parent = post_property(api)
    body = payload(*(target(room) for room in create_rooms(api, parent, 3)))
    before = effects(inventory_engine)
    monkeypatch.setattr(get_settings(), "abuse_listing_activity_threshold", 2)
    if fault == "later_draft":
        def callback(_mapper, _connection, listing):
            if listing.rentable_space_id == body["targets"][-1]["rentable_space_id"]:
                raise SQLAlchemyError("Synthetic later listing failure")
        model = Listing
    elif fault == "audit":
        def callback(_mapper, _connection, event_row):
            if event_row.action_type == "inventory.listing_linked":
                raise SQLAlchemyError("Synthetic audit failure")
        model = SecurityAuditEvent
    elif fault == "receipt":
        def callback(_mapper, _connection, _receipt):
            raise SQLAlchemyError("Synthetic receipt failure")
        model = ListingDraftBatchReceipt
    else:
        model = None
        evaluate = AbuseMonitoringService.evaluate_event

        def fail_after_indicator(self, audit):
            evaluate(self, audit)
            if self._db.scalar(select(func.count()).select_from(AbuseIndicator)):
                raise SQLAlchemyError("Synthetic abuse evaluation failure")

        monkeypatch.setattr(AbuseMonitoringService, "evaluate_event", fail_after_indicator)
    if model is not None:
        event.listen(model, "before_insert", callback)
    try:
        assert request(api, parent, body).status_code == 503
        assert effects(inventory_engine) == before
    finally:
        if model is not None:
            event.remove(model, "before_insert", callback)


def test_batch_preserves_existing_listing_trust_media_and_vacancy_history(api, inventory_engine):
    parent = post_property(api)
    source_space, target_space = create_rooms(api, parent, 2)
    source = create_advert(api, rentable_space_id=source_space)
    with Session(inventory_engine) as db:
        db.get(Listing, source).status = "active"
        db.add_all((
            ListingPhoto(photo_id=1, listing_id=source, url="https://example.test/original.jpg"),
            ListingModeration(moderation_id=1, listing_id=source, admin_id=1, decision="approved"),
            TrustVerificationRequest(
                request_id=1, user_id=1, listing_id=source,
                verification_type="property_authorization", status="approved", evidence_statement="Synthetic evidence",
            ),
        ))
        db.commit()
        VacancyService(db).create(source, 1, VacancyCreateRequest(availability_date=DAY, monthly_rent=3100), today=DAY)
    before = effects(inventory_engine)
    response = request(api, parent, payload(target(target_space)))
    assert response.status_code == 201, response.text
    assert effects(inventory_engine)[5:] == before[5:]
    with Session(inventory_engine) as db:
        assert db.get(Listing, source).status == "active"
        assert db.get(Listing, source).rentable_space_id == source_space
        assert db.scalars(select(Vacancy.listing_id)).all() == [source]
        assert db.scalars(select(ListingPhoto.listing_id)).all() == [source]
        assert db.scalars(select(TrustVerificationRequest.listing_id)).all() == [source]
        assert db.scalars(select(ListingModeration.listing_id)).all() == [source]


def test_receipt_constraint_loser_uses_fresh_read_and_rolls_back(api, inventory_engine, monkeypatch):
    first, second = post_property(api), post_property(api)
    body = payload(target(create_rooms(api, first, 1)[0]))
    assert request(api, first, body).status_code == 201
    body["targets"] = [target(create_rooms(api, second, 1)[0])]
    before = effects(inventory_engine)
    replay = ListingDraftBatchService._replay
    calls = 0

    def hide_winner_until_conflict(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        return replay(self, *args, **kwargs) if calls > 1 else None

    monkeypatch.setattr(ListingDraftBatchService, "_replay", hide_winner_until_conflict)
    response = request(api, second, body)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "request_identity_conflict"
    assert calls == 2 and effects(inventory_engine) == before


@pytest.mark.parametrize("size", [1, 5, 10])
def test_measure_create_and_replay_queries(api, inventory_engine, size):
    parent = post_property(api)
    body = payload(*(target(room) for room in create_rooms(api, parent, size)))
    statements = []

    def count(_connection, _cursor, statement, *_args):
        statements.append(statement.lstrip().split(None, 1)[0].upper())

    event.listen(inventory_engine, "before_cursor_execute", count)
    try:
        start = perf_counter()
        assert request(api, parent, body).status_code == 201
        elapsed = perf_counter() - start
        create_count = len(statements)
        statements.clear()
        start = perf_counter()
        assert request(api, parent, body).status_code == 200
        print(f"draft_batch_sql size={size} create={create_count} replay={len(statements)} "
              f"create_ms={elapsed * 1000:.2f} replay_ms={(perf_counter() - start) * 1000:.2f}")
        assert create_count > len(statements)
        assert all(keyword == "SELECT" for keyword in statements)
    finally:
        event.remove(inventory_engine, "before_cursor_execute", count)


def test_postgresql_lock_compilation_and_staging_order(api, monkeypatch):
    pg = postgresql.dialect()
    assert "FOR UPDATE OF properties" in str(batch_property_query(1, 2).compile(dialect=pg))
    sql = str(batch_room_lock_query(1, 2, [3, 1]).compile(dialect=pg))
    assert "ORDER BY rentable_spaces.rentable_space_id FOR UPDATE OF rentable_spaces" in sql
    assert "rentable_spaces.property_id =" in sql and "rentable_spaces.landlord_id =" in sql
    observed = []
    stage = LandlordListingService.stage_locked_room_draft

    def capture(self, room, change):
        observed.append(room.rentable_space_id)
        return stage(self, room, change)

    parent = post_property(api)
    rooms = create_rooms(api, parent, 3)
    monkeypatch.setattr(LandlordListingService, "stage_locked_room_draft", capture)
    response = request(api, parent, payload(*(target(room) for room in reversed(rooms))))
    assert response.status_code == 201
    assert observed == sorted(rooms)
    assert [item["rentable_space_id"] for item in response.json()["drafts"]] == list(reversed(rooms))

