from datetime import datetime
from itertools import count

from sqlalchemy import event, inspect, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models.admin_permission import AdminPermissionGrant
from app.models.lead import Lead
from app.models.listing import Listing
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.repositories.inventory_state import property_space_counts
from app.services.rental_state_token import BUSINESS_ZONE
from app.services.tenant_rental_profile_service import TenantRentalProfileService
from app.services.trust_verification_service import TrustVerificationService

from test_bulk_room_registration import declaration, register
from test_bulk_vacancies import payload as vacancy_payload, preview, submit as submit_vacancies
from test_core_inventory_api import PROPERTIES, api, auth, inventory_engine, post_property
from test_inventory_listing_integration import create_advert, create_space
from test_listing_draft_batch import payload as draft_payload, request as submit_drafts, target
from test_managed_space_capacity import portfolio

API = "/api/v1"
ME = f"{API}/users/me"


def expect(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def test_property_page_counts_match_existing_summary_with_owner_scoped_pagination(api, inventory_engine):
    first, second = post_property(api), post_property(api)
    foreign = post_property(api, user_id=2)
    create_space(api, first)
    create_space(api, foreign, owner=2)
    legacy = expect(api.get(PROPERTIES, headers=auth()))
    assert all("space_counts" not in item for item in legacy["items"])

    selects = []

    # Record the real endpoint's statements, including authentication.
    def capture_select(_conn, _cursor, statement, _params, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(inventory_engine, "before_cursor_execute", capture_select)
    try:
        response = api.get(PROPERTIES, headers=auth(), params={"space_counts": True, "limit": 1})
    finally:
        event.remove(inventory_engine, "before_cursor_execute", capture_select)
    assert response.headers["cache-control"] == "private, no-store"
    page = expect(response)
    assert len(selects) == 4
    assert [item["property_id"] for item in page["items"]] == [first]
    assert page["next_cursor"] == first
    tail = expect(api.get(PROPERTIES, headers=auth(), params={"space_counts": True, "cursor": first}))
    assert [item["property_id"] for item in tail["items"]] == [second]
    assert tail["next_cursor"] is None
    for item in page["items"] + tail["items"]:
        summary = expect(api.get(f'{PROPERTIES}/{item["property_id"]}/summary', headers=auth()))
        assert item["space_counts"] == {key: summary[key] for key in item["space_counts"]}
    owner_two = expect(api.get(PROPERTIES, headers=auth(2), params={"space_counts": True}))
    assert [item["property_id"] for item in owner_two["items"]] == [foreign]
    expect(api.get(PROPERTIES, headers=auth(3), params={"space_counts": True}), 403)
    sql = str(property_space_counts(1, [first], datetime.now(BUSINESS_ZONE).date()).compile(
        dialect=postgresql.dialect()
    ))
    assert "count(DISTINCT" in sql and "properties.landlord_id" in sql and "GROUP BY" in sql


def test_registered_property_to_completed_rental_preserves_capacity(api, inventory_engine, monkeypatch):
    day = datetime.now(BUSINESS_ZONE).date().isoformat()
    next_identity = count(5000)

    def assign_sqlite_identities(session, _context, _instances):
        if session.get_bind() is inventory_engine:
            for item in session.new:
                for column in inspect(item).mapper.primary_key:
                    if column.identity is not None and getattr(item, column.key) is None:
                        setattr(item, column.key, next(next_identity))

    # The journey starts with previously verified synthetic participants. Trust
    # evidence capture, access and decision rules have separate regression tests.
    monkeypatch.setattr(TrustVerificationService, "require_tenant_enquiry_verification", lambda *_: None)
    monkeypatch.setattr(TrustVerificationService, "require_landlord_listing_verification", lambda *_: None)
    event.listen(Session, "before_flush", assign_sqlite_identities)
    try:
        _complete_journey(api, inventory_engine, day)
    finally:
        event.remove(Session, "before_flush", assign_sqlite_identities)


def _complete_journey(api, engine, day):
    with Session(engine) as db:
        db.add_all((
            User(user_id=4, full_name="Synthetic moderator", email="moderator@example.test", phone_no="0700000004"),
            Role(role_id=3, name="admin"),
        ))
        db.flush()
        db.add_all((UserRole(user_id=4, role_id=3), AdminPermissionGrant(user_id=4, permission="listings.review")))
        db.commit()

    property_id = post_property(api)
    single_room = create_space(api, property_id, space_key="single-room")
    rooms = expect(register(api, property_id, [declaration(1), declaration(2)]), 201)["rooms"]
    single = create_advert(api, rentable_space_id=single_room, date_available=day)
    drafts = expect(submit_drafts(api, property_id, draft_payload(*[
        target(room["rentable_space_id"], date_available=day) for room in rooms
    ])), 201)["drafts"]
    listing_ids = [single, *(item["listing_id"] for item in drafts)]
    assert portfolio(api)["active_managed_spaces"] == 3
    assert not portfolio(api)["reconciliation_incomplete"]
    # A cancelled vacancy in each draft establishes history before publication.
    # Bulk preparation protects already-public legacy listings with no history.
    for listing_id in listing_ids:
        public = f"{API}/listings/{listing_id}"
        draft = expect(api.post(f"{public}/vacancies", headers=auth(), json={
            "availability_date": day, "monthly_rent": "3200",
        }), 201)
        expect(api.post(f'{ME}/vacancies/{draft["vacancy_id"]}/cancel', headers=auth()))
        expect(api.post(f"{public}/submit", headers=auth()))
        expect(api.get(public), 404)
        expect(api.post(f"{API}/admin/listings/{listing_id}/approve", headers=auth(2)), 403)
        assert expect(api.post(f"{API}/admin/listings/{listing_id}/approve", headers=auth(4)))["status"] == "active"

    profile_path = f"{ME}/rental-profile"
    expect(api.post(profile_path, headers=auth(3)), 201)
    expect(api.patch(profile_path, headers=auth(3), json={
        "minimum_budget": 2000, "maximum_budget": 4000, "expected_move_in_date": day,
        "preferred_room_type": "single_room", "preferred_area_ids": [1],
    }))
    expect(api.post(f"{ME}/ready-to-move/activate", headers=auth(3), json={
        "consent_accepted": True, "consent_version": TenantRentalProfileService.CURRENT_CONSENT_VERSION,
    }))
    event_keys = select(NotificationOutboxEvent.event_key).order_by(NotificationOutboxEvent.event_key)
    with Session(engine) as db:
        prior_events = db.scalars(event_keys).all()
    prepared = expect(submit_vacancies(api, property_id, vacancy_payload(preview(api, property_id))), 201)
    vacancies = prepared["vacancies"]
    assert len(vacancies) == 3
    matches_path = f"{profile_path}/matches"
    assert expect(api.get(matches_path, headers=auth(3)))["items"] == []
    with Session(engine) as db:
        assert db.scalars(event_keys).all() == prior_events

    selected = next(item for item in vacancies if item["listing_id"] == single)
    vacancy_path = f'{ME}/vacancies/{selected["vacancy_id"]}'
    expect(api.post(f"{vacancy_path}/open", headers=auth()))
    expect(api.get(f"{vacancy_path}/matches", headers=auth(2)), 404)
    landlord_matches = expect(api.get(f"{vacancy_path}/matches", headers=auth()))["items"]
    assert len(landlord_matches) == 1 and "tenant_id" not in landlord_matches[0]
    match, = expect(api.get(matches_path, headers=auth(3)))["items"]
    assert match["vacancy_id"] == selected["vacancy_id"]
    enquiry = expect(api.post(f"{API}/listings/{single}/contact-requests",
        params={"match_exposure_id": match["match_exposure_id"]},
        headers=auth(3, **{"X-Match-Review": match["match_review"]}),
    ), 201)
    expect(api.patch(f'{API}/contact-requests/{enquiry["request_id"]}', headers=auth(), json={"status": "approved"}))
    conversations = expect(api.get(f"{ME}/conversations", headers=auth(3)))
    assert conversations
    assert expect(api.get(f"{ME}/conversations", headers=auth(2))) == []

    with Session(engine) as db:
        lead = db.scalars(select(Lead).where(Lead.contact_request_id == enquiry["request_id"])).one()
        lead_id = lead.lead_id
        assert lead.vacancy_id == selected["vacancy_id"]
    for stage in ("CONTACTED", "INTERESTED"):
        expect(api.patch(f"{ME}/leads/{lead_id}/stage", headers=auth(), json={"stage": stage}))
    fill = {"lead_id": lead_id, "tenant_id": 3, "move_in_date": day}
    expect(api.post(f"{vacancy_path}/fill", headers=auth(2), json=fill), 403)
    completed = expect(api.post(f"{vacancy_path}/fill", headers=auth(), json=fill))
    assert completed["occupancy"]["listing_id"] == single
    assert completed["closed_enquiry_count"] == 1
    assert expect(api.get(matches_path, headers=auth(3)))["items"] == []
    expect(api.get(f"{API}/listings/{single}"), 404)
    capacity = portfolio(api)
    assert capacity["active_managed_spaces"] == 3
    assert capacity["spaces_with_current_occupancies"] == 1
    assert portfolio(api, 2)["active_managed_spaces"] == 0
    with Session(engine) as db:
        lead = db.get(Lead, lead_id)
        assert lead.stage == "RENTED" and lead.billing_eligible is False
        assert db.get(Listing, single).availability_status == "occupied"
        events = db.scalars(select(NotificationOutboxEvent.event_type).where(
            NotificationOutboxEvent.vacancy_id == selected["vacancy_id"]
        )).all()
        assert {"vacancy_available", "vacancy_filled"} <= set(events)
    expect(api.post(f"{ME}/ready-to-move/pause", headers=auth(3)))
    expect(api.get(matches_path, headers=auth(3)), 409)
