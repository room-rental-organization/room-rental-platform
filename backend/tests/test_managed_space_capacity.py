from datetime import date, datetime, timezone
from time import perf_counter
from uuid import UUID

import pytest
from sqlalchemy import create_engine, event, insert
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models.inventory import Property, RentableSpace
from app.models.listing_moderation import ListingModeration
from app.repositories.inventory_state import inventory_state, inventory_summary, portfolio_listing_reconciliation
from app.schemas.vacancy import VacancyCreateRequest
from app.services.inventory_service import InventoryService
from app.services.vacancy_service import VacancyService

from test_bulk_room_registration import declaration, register
from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property
from test_inventory_lifecycle import PORTFOLIO, add_listing, add_occupancy, add_vacancy, lifecycle_enabled, transition
from test_inventory_listing_integration import create_space


def portfolio(api, owner=1):
    result = api.get(PORTFOLIO, headers=auth(owner))
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "private, no-store"
    return result.json()


def test_capacity_across_registration_lifecycle_and_ownership(api, inventory_engine, lifecycle_enabled):
    assert portfolio(api)["reconciliation_incomplete"] is False
    primary, secondary = post_property(api), post_property(api)
    other = post_property(api, user_id=2)
    create_space(api, other, owner=2)
    batch = [declaration(i) for i in range(3)]
    created = register(api, primary, batch)
    assert created.status_code == 201
    assert register(api, primary, batch).status_code == 200
    occupied, advertised, free = [room["rentable_space_id"] for room in created.json()["rooms"]]
    create_space(api, secondary)
    assert portfolio(api)["active_managed_spaces"] == 4
    assert portfolio(api, 2)["active_managed_spaces"] == 1
    assert api.get(PORTFOLIO, headers=auth(3)).status_code == 403
    assert api.get(PORTFOLIO).status_code == 401
    assert api.get(f"{PROPERTIES}/{other}/summary", headers=auth()).status_code == 404

    with Session(inventory_engine) as db:
        add_listing(db, occupied, listing_id=100, availability="occupied")
        add_occupancy(db, add_vacancy(db, 100))
        add_listing(db, advertised, listing_id=101, status="active")
        db.add(ListingModeration(moderation_id=1, listing_id=101, admin_id=1, decision="approved"))
        db.commit()
        service = VacancyService(db)
        terms = VacancyCreateRequest(availability_date=date.today(), monthly_rent=2400)
        for i in range(3):
            vacancy = service.create(101, 1, terms)
            assert portfolio(api)["active_managed_spaces"] == 4
            service.open(vacancy.vacancy_id, 1)
            assert portfolio(api)["active_managed_spaces"] == 4
            service.cancel(vacancy.vacancy_id, 1)
        summary = portfolio(api)
        assert summary["spaces_with_current_occupancies"] == 1
        assert summary["unmapped_legacy_listings"] == summary["invalid_listing_links"] == 0
        assert summary["reconciliation_incomplete"] is False

    archived = transition(api, f"{SPACES}/{free}/archive")
    assert archived.status_code == 200, archived.text
    assert portfolio(api)["active_managed_spaces"] == 3
    assert portfolio(api)["archived_spaces"] == 1
    restored = transition(api, f"{SPACES}/{free}/restore", version=2)
    assert restored.status_code == 200, restored.text
    assert portfolio(api)["active_managed_spaces"] == 4
    assert portfolio(api)["archived_spaces"] == 0
    property_summary = api.get(f"{PROPERTIES}/{primary}/summary", headers=auth()).json()
    assert property_summary["active_managed_spaces"] == 3
    assert "unmapped_legacy_listings" not in property_summary


def test_active_space_under_archived_parent_is_counted_and_flagged(api, inventory_engine):
    property_id = post_property(api)
    create_space(api, property_id)
    with Session(inventory_engine) as db:
        # Simulate an inconsistent old snapshot. Normal archival blocks this state.
        parent = db.get(Property, property_id)
        parent.archived_at = datetime.now(timezone.utc)
        parent.archived_by_user_id = 1
        db.commit()
    data = portfolio(api)
    assert data["active_managed_spaces"] == 1
    assert data["archived_spaces"] == 0
    assert data["spaces_requiring_reconciliation"] == 1
    assert data["reconciliation_incomplete"] is True


def test_capacity_cannot_double_count_repeated_space_facts(api, inventory_engine):
    create_space(api, post_property(api))
    room_facts = inventory_state(1, date.today())
    repeated = room_facts.union_all(inventory_state(1, date.today()))
    query = inventory_summary(repeated)
    assert "count(DISTINCT" in str(query.compile(dialect=postgresql.dialect()))
    with Session(inventory_engine) as db:
        result = db.execute(query).mappings().one()
        assert result["total_spaces"] == result["active_managed_spaces"] == result["unlinked_spaces"] == 1


def test_reconciliation_reports_owner_gaps_without_counting_foreign_spaces():
    # Deliberately omit production uniqueness and foreign-key guards in this read-only test fixture.
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as db:
            db.exec_driver_sql("CREATE TABLE rentable_spaces (rentable_space_id INTEGER, landlord_id INTEGER)")
            db.exec_driver_sql("CREATE TABLE listings (listing_id INTEGER, landlord_id INTEGER, rentable_space_id INTEGER)")
            db.exec_driver_sql("INSERT INTO rentable_spaces VALUES (1, 1), (2, 2)")
            db.exec_driver_sql(
                "INSERT INTO listings VALUES (10, 1, NULL), (11, 1, 1), (12, 1, 1),"
                " (13, 1, 2), (14, 1, 999), (15, 2, NULL), (16, 2, 2)",
            )
            assert db.execute(portfolio_listing_reconciliation(1)).one() == (1, 3)
            assert db.execute(portfolio_listing_reconciliation(2)).one() == (1, 0)
    finally:
        engine.dispose()


@pytest.mark.parametrize("size", [10, 100, 1000])
def test_capacity_query_count_and_timing(api, inventory_engine, size):
    properties = [post_property(api) for _ in range(3)]
    timestamp = datetime.now(timezone.utc)
    with inventory_engine.begin() as db:
        db.execute(insert(RentableSpace.__table__), [
            {
                "landlord_id": 1, "property_id": properties[i % len(properties)], "name": f"Fixture room {i}",
                "space_key": f"room-{i}", "origin": "manual",
                "client_request_id": UUID(int=i + 1), "create_request_hash": bytes(32),
                "membership_confirmed_at": timestamp, "membership_confirmed_by_user_id": 1,
            }
            for i in range(size)
        ])
    with Session(inventory_engine) as db:
        # Add canonical and unmapped advertisements plus several histories per advertised room.
        for index in range(1, size // 10 + 1):
            listing_id = 1000 + index
            add_listing(db, index, listing_id=listing_id)
            add_listing(db, listing_id=2000 + index)
            for _ in range(3):
                add_vacancy(db, listing_id, status="cancelled")
        db.commit()

    statements = []

    def capture(_conn, _cursor, statement, _params, _context, _many):
        statements.append(statement)

    event.listen(inventory_engine, "before_cursor_execute", capture)
    try:
        with Session(inventory_engine) as db:
            started = perf_counter()
            summary = InventoryService(db).summarize(1)
            service_ms = (perf_counter() - started) * 1000
            assert len(statements) == 1
            assert summary.active_managed_spaces == size
            assert summary.unmapped_legacy_listings == size // 10
            assert summary.reconciliation_incomplete
        statements.clear()
        started = perf_counter()
        result = portfolio(api)
        http_ms = (perf_counter() - started) * 1000
        assert len(statements) == 3
        assert result["active_managed_spaces"] == size
        print(f"capacity spaces={size} service_sql=1 service_ms={service_ms:.2f} "
              f"http_sql=3 http_ms={http_ms:.2f}")
    finally:
        event.remove(inventory_engine, "before_cursor_execute", capture)
