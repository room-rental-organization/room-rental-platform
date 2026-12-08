from datetime import date, datetime, time, timedelta

from sqlalchemy import event, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.services.inventory_service import InventoryService

from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property, seed_provisional
from test_inventory_lifecycle import add_listing, add_occupancy, add_vacancy
from test_inventory_listing_integration import create_space


PORTFOLIO = "/api/v1/users/me/inventory/summary"


def test_independent_room_states_match_property_and_portfolio_summaries(api, inventory_engine):
    property_id = post_property(api)
    spaces = [create_space(api, property_id, space_key=f"room-{position}") for position in range(7)]
    legacy = seed_provisional(inventory_engine)
    today = date.today()
    with Session(inventory_engine) as db:
        for index, space in enumerate(spaces[:6], start=100):
            add_listing(db, space, listing_id=index, status="active" if index == 100 else "closed")
        add_listing(db, legacy, listing_id=110, status="pending")
        upcoming = add_vacancy(db, 100, status="upcoming")
        upcoming.availability_date = today + timedelta(days=10)
        upcoming.expires_at = datetime.combine(today + timedelta(days=12), time(12))
        upcoming_id = upcoming.vacancy_id
        add_occupancy(db, add_vacancy(db, 100), move_in_offset=0)  # Inclusive move-in.
        add_vacancy(db, 101, status="open")
        add_vacancy(db, 102, status="paused")
        add_occupancy(db, add_vacancy(db, 102), move_in_offset=4)
        add_occupancy(db, add_vacancy(db, 103), move_out_offset=0)  # Exclusive move-out.
        add_vacancy(db, 104)  # Filled vacancy without an occupancy record.
        archived = db.get(RentableSpace, spaces[5])
        archived.archived_at = datetime.now()
        archived.archived_by_user_id = 1
        add_vacancy(db, 105, status="open")  # Simulated archived workflow drift.
        db.commit()

    response = api.get(f"{SPACES}?property_id={property_id}", headers=auth())
    assert response.headers["cache-control"] == "private, no-store"
    items = response.json()["items"]
    assert [item["rentable_space_id"] for item in items] == spaces
    states = [item["rental_state"] for item in items]
    assert states[0] == {
        "as_of_date": today.isoformat(),
        "listing_status": "active",
        "listing_room_type": "single_room",
        "listing_monthly_rent": "2400.00",
        "active_vacancy": {
            "vacancy_id": upcoming_id, "status": "upcoming",
            "availability_date": (today + timedelta(days=10)).isoformat(),
            "expires_at": datetime.combine(today + timedelta(days=12), time(12)).isoformat(),
        },
        "current_occupancy": True,
        "future_occupancy": False,
        "reconciliation_required": False,
        "reconciliation_reasons": [],
    }
    assert states[1]["active_vacancy"]["status"] == "open"
    assert states[1]["current_occupancy"] is False
    assert states[2]["active_vacancy"]["status"] == "paused"
    assert states[2]["current_occupancy"] is False
    assert states[2]["future_occupancy"] is True
    assert states[3]["active_vacancy"] is None  # A historical vacancy remains terminal.
    assert states[3]["current_occupancy"] is False
    assert states[3]["future_occupancy"] is False
    assert states[3]["reconciliation_reasons"] == []
    assert states[4]["active_vacancy"] is None
    assert states[4]["current_occupancy"] is None
    assert states[4]["reconciliation_reasons"] == ["filled_vacancy_missing_occupancy"]
    assert states[5]["reconciliation_reasons"] == ["archived_room_with_activity"]
    assert items[5]["archived_at"] is not None
    assert states[6]["listing_status"] is None
    assert states[6]["listing_room_type"] is None
    assert states[6]["listing_monthly_rent"] is None
    assert states[6]["active_vacancy"] is None
    assert states[6]["current_occupancy"] is None
    assert states[6]["future_occupancy"] is None
    assert states[6]["reconciliation_required"] is False
    assert items[6]["listing_id"] is None

    legacy_item = api.get(f"{SPACES}/{legacy}", headers=auth()).json()
    assert legacy_item["membership_state"] == "provisional"
    assert legacy_item["rental_state"]["listing_status"] == "pending"
    assert legacy_item["rental_state"]["reconciliation_reasons"] == ["provisional_membership"]
    property_summary = api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth()).json()
    portfolio = api.get(PORTFOLIO, headers=auth()).json()
    assert property_summary["spaces_with_current_occupancies"] == sum(s["current_occupancy"] is True for s in states)
    assert property_summary["spaces_requiring_reconciliation"] == sum(s["reconciliation_required"] for s in states)
    assert property_summary["spaces_without_active_vacancy"] == sum(s["active_vacancy"] is None for s in states)
    for status in ("open", "paused", "upcoming"):
        count = sum(s["active_vacancy"] is not None and s["active_vacancy"]["status"] == status for s in states)
        assert property_summary[f"spaces_with_{status}_vacancies"] == portfolio[f"spaces_with_{status}_vacancies"] == count
    assert portfolio["spaces_requiring_reconciliation"] == property_summary["spaces_requiring_reconciliation"] + 1
    assert portfolio["spaces_with_current_occupancies"] == property_summary["spaces_with_current_occupancies"]

    for item in items:
        detail = api.get(f"{SPACES}/{item['rentable_space_id']}", headers=auth())
        assert detail.json() == item
        assert detail.headers["etag"] == f'"{item["row_version"]}"'
        assert detail.headers["cache-control"] == "private, no-store"
    for term in ("tenant_id", "occupancy_id", "move_in_date", "move_out_date", "phone", "evidence", '"monthly_rent"'):
        assert term not in response.text


def test_missing_records_and_legacy_availability_are_reported_as_unknown(api, inventory_engine):
    property_id = post_property(api)
    room = create_space(api, property_id)
    missing_legacy = seed_provisional(inventory_engine)
    with Session(inventory_engine) as db:
        add_listing(db, room, status="taken", availability="occupied")
        # A taken listing's historical rent does not prove an in-effect occupancy.
        add_occupancy(db, add_vacancy(db), move_out_offset=-1)
        db.get(Property, property_id).archived_at = datetime.now()
        db.get(Property, property_id).archived_by_user_id = 1
        db.commit()

    state = api.get(f"{SPACES}/{room}", headers=auth()).json()["rental_state"]
    assert state["listing_status"] == "taken"
    assert state["current_occupancy"] is None
    assert state["future_occupancy"] is None
    assert set(state["reconciliation_reasons"]) == {
        "active_room_under_archived_property", "legacy_occupancy_unconfirmed",
    }
    state = api.get(f"{SPACES}/{missing_legacy}", headers=auth()).json()["rental_state"]
    assert set(state["reconciliation_reasons"]) == {"provisional_membership", "legacy_listing_missing"}
    assert state["active_vacancy"] is None


def test_owner_and_role_guards_and_inconsistent_foreign_listing_do_not_leak(api, inventory_engine):
    property_id = post_property(api)
    room = create_space(api, property_id)
    other_property = post_property(api, user_id=2)
    other = create_space(api, other_property, owner=2)
    with Session(inventory_engine) as db:
        add_listing(db, room)
        add_vacancy(db, status="open")
        db.commit()

    for url in (f"{SPACES}/{room}", f"{SPACES}?property_id={property_id}"):
        assert api.get(url).status_code == 401
        assert api.get(url, headers=auth(3)).status_code == 403
        result = api.get(url, headers=auth(2))
        assert (result.status_code, result.json()) == (404, {"detail": "Inventory resource not found."})
    assert [item["rentable_space_id"] for item in api.get(SPACES, headers=auth(2)).json()["items"]] == [other]

    # Simulate a database with an invalid legacy link in an otherwise isolated fixture.
    with inventory_engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            conn.execute(update(Listing).where(Listing.listing_id == 100).values(landlord_id=2))
            conn.commit()
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
    state = api.get(f"{SPACES}/{room}", headers=auth()).json()
    assert state["listing_id"] is None
    assert state["rental_state"]["listing_status"] is None
    assert state["rental_state"]["listing_room_type"] is None
    assert state["rental_state"]["listing_monthly_rent"] is None
    assert state["rental_state"]["active_vacancy"] is None
    assert state["rental_state"]["current_occupancy"] is None
    assert state["rental_state"]["reconciliation_reasons"] == ["listing_ownership_mismatch"]
    summary = api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth()).json()
    assert summary["linked_spaces"] == 0
    assert summary["spaces_with_open_vacancies"] == 0
    assert summary["spaces_requiring_reconciliation"] == 1


def test_page_scope_query_count_and_offline_postgresql_compilation(api, inventory_engine):
    property_id = post_property(api)
    spaces = [create_space(api, property_id, space_key=f"room-{position}") for position in range(4)]
    property2 = post_property(api, user_id=2)
    create_space(api, property2, owner=2)
    assert api.get(f"{SPACES}?limit=101", headers=auth()).status_code == 422

    statements = []
    def capture(_conn, clauseelement, _multiparams, _params, _execution_options):
        statements.append(clauseelement)

    event.listen(inventory_engine, "before_execute", capture)
    try:
        with Session(inventory_engine) as db:
            service = InventoryService(db)
            page = service.list_spaces(1, limit=1)
            assert [item.rentable_space_id for item in page.items] == spaces[:1]
            assert page.next_cursor == spaces[0]
            assert len(statements) == 1
            sql = str(statements.pop().compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
            ))
            assert "WITH owned_room_window AS" in sql
            assert "LIMIT 2" in sql and "LIMIT 1" in sql
            assert "LEFT OUTER JOIN vacancies" in sql
            assert "listings.landlord_id = rentable_spaces.landlord_id" in sql
            assert "move_out_date >" in sql
            assert "listings.monthly_rent AS listing_monthly_rent" in sql
            assert "tenant_id" not in sql and "vacancies.monthly_rent" not in sql and "occupancies.monthly_rent" not in sql

            page = service.list_spaces(1, limit=100, cursor=spaces[0])
            assert [item.rentable_space_id for item in page.items] == spaces[1:]
            assert page.next_cursor is None
            assert len(statements) == 1
            statements.clear()
            assert len(service.list_spaces(1, property_id=property_id).items) == 4
            assert len(statements) == 2  # Existing separate property ownership check.
            statements.clear()
            assert service.get_space(1, spaces[-1]).rentable_space_id == spaces[-1]
            assert len(statements) == 1
    finally:
        event.remove(inventory_engine, "before_execute", capture)

