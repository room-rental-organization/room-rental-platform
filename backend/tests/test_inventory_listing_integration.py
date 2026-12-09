from datetime import date, datetime, timedelta
from itertools import count

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.amenity import Amenity
from app.models.area import Area
from app.models.conversation import Conversation, ConversationParticipant, Message
from app.models.assistant import AssistantConversation, AssistantMessage
from app.models.contact_request import ContactRequest
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead
from app.models.listing import Listing, ListingPhoto
from app.models.listing_moderation import ListingModeration
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.security_audit import SecurityAuditEvent
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.trust_verification import TrustVerificationRequest
from app.models.user import User
from app.models.vacancy import Occupancy, Vacancy
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.inventory import ListingLinkRequest
from app.schemas.landlord_listing import ListingCreateRequest
from app.schemas.vacancy import VacancyCompletionRequest, VacancyCreateRequest
from app.services.assistant_service import AssistantService
from app.services.inventory_service import InventoryConflictError, InventoryService
from app.services.landlord_listing_service import LandlordListingService
from app.services.tenant_rental_profile_service import TenantRentalProfileService
from app.services.rental_state_token import BUSINESS_ZONE
from app.services.vacancy_matching_service import VacancyMatchingService
from app.services.vacancy_service import VacancyService, VacancyStateError

from test_core_inventory_api import (
    PROPERTIES,
    SPACES,
    api,
    auth,
    inventory_engine,
    post_property,
    seed_provisional,
    space_input,
)


LISTINGS_API = "/api/v1/listings"
DAY = date(2026, 12, 7)


@pytest.fixture(autouse=True)
def sqlite_legacy_identities():
    # These older tables use PostgreSQL bigint identity without a SQLite variant.
    listing_ids = count(5000)
    message_ids = count(5000)
    request_ids = count(8000)
    conversation_ids = count(9000)

    def assign_listing_id(_mapper, _connection, item):
        if item.listing_id is None:
            item.listing_id = next(listing_ids)

    def assign_message_id(_mapper, _connection, item):
        if item.message_id is None:
            item.message_id = next(message_ids)

    def assign_request_id(_mapper, _connection, item):
        if item.request_id is None:
            item.request_id = next(request_ids)

    event.listen(Listing, "before_insert", assign_listing_id)
    def assign_conversation_id(_mapper, _connection, item):
        if item.conversation_id is None:
            item.conversation_id = next(conversation_ids)

    event.listen(ContactRequest, "before_insert", assign_request_id)
    event.listen(Conversation, "before_insert", assign_conversation_id)
    event.listen(AssistantMessage, "before_insert", assign_message_id)
    try:
        yield
    finally:
        event.remove(Listing, "before_insert", assign_listing_id)
        event.remove(ContactRequest, "before_insert", assign_request_id)
        event.remove(Conversation, "before_insert", assign_conversation_id)
        event.remove(AssistantMessage, "before_insert", assign_message_id)


def listing_input(**overrides):
    return {
        "area_id": 1,
        "title": "Synthetic room",
        "description": "Synthetic public description",
        "room_type": "single_room",
        "monthly_rent": "2400.00",
        "deposit_amount": "900.00",
        "address": "Synthetic public address",
        "date_available": DAY.isoformat(),
        **overrides,
    }


def create_space(api, parent, *, owner=1, **changes):
    response = api.post(f"{PROPERTIES}/{parent}/rentable-spaces", json=space_input(**changes), headers=auth(owner))
    assert response.status_code == 201, response.text
    return response.json()["rentable_space_id"]


def create_advert(api, *, owner=1, **changes):
    response = api.post(LISTINGS_API, json=listing_input(**changes), headers=auth(owner))
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "draft"
    assert "rentable_space_id" not in response.json()
    return response.json()["listing_id"]


def link_path(space):
    return f"{SPACES}/{space}/link-listing"


def link(api, space, listing, *, version='"1"', owner=1, **changes):
    headers = auth(owner, **({"If-Match": version} if version is not None else {}))
    return api.post(link_path(space), json={"listing_id": listing, "confirmed": True, **changes}, headers=headers)


def test_b1_profiles_survive_new_client_and_keep_registration_atomic(api, inventory_engine, monkeypatch):
    with Session(inventory_engine) as db:
        db.add(Amenity(amenity_id=1, name="Wi-Fi"))
        db.commit()
    private_address = "27 Synthetic Lane"
    parent = post_property(
        api, private_address=private_address, facility_ids=[1],
        location={"source": "google_street_selection", "google_place_id": "synthetic-place-id"},
    )
    declarations = []
    for label, room_type, rent, number in (
        ("Sharing", "shared_room", "3900", 5), ("Single", "single_room", "2500", 3),
    ):
        for index in range(1, number + 1):
            room = space_input(
                name=f"{label} {index}", space_key=f"{label.lower()}-{index}",
                advertisement_defaults={
                    "room_type": room_type, "monthly_rent": rent, "deposit_amount": "0",
                    "description": f"{label} furnished room", "amenity_ids": [1],
                },
            )
            room.pop("confirmed")
            declarations.append(room)
    path = f"{PROPERTIES}/{parent}/rentable-spaces/bulk"
    payload = {"confirmed": True, "rooms": declarations}
    declarations[-1]["advertisement_defaults"]["amenity_ids"] = [999]
    assert api.post(path, json=payload, headers=auth()).status_code == 422
    assert api.get(f"{PROPERTIES}/{parent}/summary", headers=auth()).json()["active_managed_spaces"] == 0
    declarations[-1]["advertisement_defaults"]["amenity_ids"] = [1]
    created = api.post(path, json=payload, headers=auth())
    assert created.status_code == 201, created.text
    assert api.post(path, json=payload, headers=auth()).status_code == 200
    declarations[-1]["advertisement_defaults"]["description"] = "Changed intent"
    assert api.post(path, json=payload, headers=auth()).status_code == 409
    room = created.json()["rooms"][6]
    room_id = room["rentable_space_id"]
    original_listing = create_advert(api, rentable_space_id=room_id, address="Fixture Area")
    assert api.get(LISTINGS_API).json() == []
    other_room_id = created.json()["rooms"][7]["rentable_space_id"]
    with TestClient(api.app) as returning:
        owner_property = returning.get(f"{PROPERTIES}/{parent}", headers=auth()).json()
        assert owner_property["location"]["google_place_id"] == "synthetic-place-id"
        assert owner_property["facility_ids"] == [1]
        defaults = returning.get(f"{SPACES}/{other_room_id}", headers=auth()).json()["advertisement_defaults"]
        assert defaults["room_type"] == "single_room"
        assert defaults["pricing_basis"] == "whole_room_month"
        assert returning.get(f"{SPACES}/{room_id}", headers=auth(2)).status_code == 404
        listing = create_advert(returning, rentable_space_id=other_room_id, address="Fixture Area",
                                google_place_id=owner_property["location"]["google_place_id"],
                                monthly_rent=defaults["monthly_rent"], deposit_amount=defaults["deposit_amount"],
                                room_type=defaults["room_type"], description="Reviewed separately for this advertisement.")
        assert returning.get(f"{LISTINGS_API}/{listing}").status_code == 404
        own_advertisements = returning.get("/api/v1/users/me/listings", headers=auth()).json()
        draft = next(ad for ad in own_advertisements if ad["listing_id"] == listing)
        assert draft["address"] == "Fixture Area" and draft["google_place_id"] == "synthetic-place-id"
        assert draft["latitude"] is None and draft["longitude"] is None
        assert private_address not in str(draft)
        assert returning.get(f"{SPACES}/{other_room_id}", headers=auth()).json()["advertisement_defaults"] == defaults
    with Session(inventory_engine) as db:
        assert all(space.publication_policy == "confirmed_opening" for space in db.scalars(select(RentableSpace)))
        for model in (Vacancy, Occupancy, NotificationOutboxEvent):
            assert db.scalar(select(func.count()).select_from(model)) == 0

    monkeypatch.setattr(get_settings(), "strict_publication_enabled", True)
    today = datetime.now(BUSINESS_ZONE).date()
    with Session(inventory_engine) as db:
        db.get(Listing, original_listing).status = "active"
        db.add(ListingModeration(moderation_id=1, listing_id=original_listing, admin_id=1, decision="approved"))
        db.add(TenantRentalProfile(
            tenant_id=3, minimum_budget=2000, maximum_budget=4000,
            preferred_room_type="single_room", expected_move_in_date=today,
            expected_duration_months=12, participation_status="active",
            consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            consented_at=datetime.now(), preferred_locations=[db.get(Area, 1)],
        ))
        tenant = db.get(User, 3)
        tenant.phone_verified_at = datetime.now()
        tenant.phone_verified_expires_at = datetime.now() + timedelta(days=30)
        db.add(TrustVerificationRequest(
            request_id=1, user_id=3, verification_type="tenant_identity", status="approved",
            evidence_statement="Synthetic evidence", expires_at=datetime.now() + timedelta(days=30),
        ))
        db.commit()
        assert api.get(f"{LISTINGS_API}/{original_listing}").status_code == 404
        vacancy_service = VacancyService(db)
        terms = VacancyCreateRequest(availability_date=today, monthly_rent=2700)
        first = vacancy_service.create(original_listing, 1, terms, today=today)
        assert first.status == "upcoming"
        assert api.get(LISTINGS_API).json() == []
        vacancy_service.open(first.vacancy_id, 1, today=today)
        assert api.get(f"{LISTINGS_API}/{original_listing}").json()["effective_availability_date"] == today.isoformat()
        matches = VacancyMatchingService(db).find_for_tenant(3, limit=10, offset=0, today=today)
        assert [match.listing_id for match in matches.items] == [original_listing]
        enquiry = api.post(f"{LISTINGS_API}/{original_listing}/contact-requests", headers=auth(3))
        assert enquiry.status_code == 201, enquiry.text
        lead = db.scalar(select(Lead).where(Lead.contact_request_id == enquiry.json()["request_id"]))
        lead.stage = "INTERESTED"
        db.commit()
        completed = vacancy_service.complete(
            first.vacancy_id, 1, VacancyCompletionRequest(tenant_id=3, move_in_date=today, lead_id=lead.lead_id),
        )
        assert db.get(Lead, lead.lead_id).stage == "RENTED"
        assert completed.occupancy.listing_id == original_listing
        assert api.get(f"{LISTINGS_API}/{original_listing}").status_code == 404
        assert VacancyMatchingService(db).find_for_tenant(3, limit=10, offset=0, today=today).items == []
        occupancy = db.get(Occupancy, completed.occupancy.occupancy_id)
        occupancy.move_out_date = today
        db.commit()
        subsequent = vacancy_service.create(original_listing, 1, terms, today=today)
        vacancy_service.open(subsequent.vacancy_id, 1, today=today)
        assert subsequent.vacancy_id != first.vacancy_id
        assert db.get(Listing, original_listing).rentable_space_id == room_id
        assert api.get(f"{LISTINGS_API}/{original_listing}").status_code == 200
        assert api.get(f"{PROPERTIES}/{parent}/summary", headers=auth()).json()["active_managed_spaces"] == 8


def test_b1_strict_search_uses_the_opening_and_filter_bound_cursor(api, inventory_engine, monkeypatch):
    monkeypatch.setattr(get_settings(), "strict_publication_enabled", True)
    parent = post_property(api, private_address="27 Private Lane")
    room = create_space(api, parent)
    assert api.post(LISTINGS_API, json=listing_input(), headers=auth()).status_code == 409
    listing = create_advert(api, rentable_space_id=room, address="27 Private Lane",
                            latitude=-26.2, longitude=28.0)
    now = datetime.now(BUSINESS_ZONE).date()
    opening = now - timedelta(days=1)
    with Session(inventory_engine) as db:
        strict = db.get(Listing, listing)
        strict.status = "active"
        db.add(ListingModeration(moderation_id=1, listing_id=listing, admin_id=1, decision="approved"))
        db.commit()
    assert api.get(f"{LISTINGS_API}/{listing}").status_code == 404
    with Session(inventory_engine) as db:
        db.add(Vacancy(listing_id=listing, status="open",
                       availability_date=opening, monthly_rent="2400"))
        for remote_id in (5100, 5101):
            db.add(Listing(listing_id=remote_id, landlord_id=1, area_id=1,
                           **{k: v for k, v in listing_input(address="Fixture Area").items()
                              if k not in {"area_id", "date_available"}},
                           status="active", date_available=opening, latitude=-26.2, longitude=28.0))
            db.flush()
            db.add(ListingModeration(moderation_id=remote_id, listing_id=remote_id, admin_id=1, decision="approved"))
        db.commit()
    params = {"limit": 1, "locality": "Fixture", "available_by": now.isoformat(),
              "latitude": -26.2, "longitude": 28, "radius_km": 5, "sort": "rent_asc"}
    first = api.get(f"{LISTINGS_API}/search", params=params)
    assert first.status_code == 200, first.text
    result = first.json()
    assert result["has_more"] and result["items"][0]["listing_id"] == listing
    assert result["items"][0]["effective_availability_date"] == opening.isoformat()
    assert result["items"][0]["address"] == "Fixture Area"
    detail = api.get(f"{LISTINGS_API}/{listing}").json()
    assert detail["availability_source"] == "vacancy"
    second = api.get(f"{LISTINGS_API}/search", params={**params, "cursor": result["next_cursor"]}).json()
    assert second["items"][0]["listing_id"] == 5100
    assert api.get(f"{LISTINGS_API}/search", params={
        **params, "min_rent": 1500, "cursor": result["next_cursor"],
    }).status_code == 422
    with Session(inventory_engine) as db:
        db.scalar(select(Vacancy).where(Vacancy.listing_id == listing)).status = "paused"
        db.commit()
    assert api.get(f"{LISTINGS_API}/{listing}").status_code == 404


def test_b1_inbox_summaries_are_bounded_and_participant_scoped(api, inventory_engine):
    listing = create_advert(api, title="Safe room", address="27 Fixture Road")
    with Session(inventory_engine) as db:
        db.add(ContactRequest(request_id=15, listing_id=listing, tenant_id=3, status="approved"))
        db.flush()
        db.add(Conversation(conversation_id=20, contact_request_id=15))
        db.flush()
        db.add_all([ConversationParticipant(conversation_id=20, user_id=user_id) for user_id in (1, 3)])
        db.add(Message(message_id=21, conversation_id=20, sender_id=3, status="sent",
                       content="Please use test@example.test for the enquiry."))
        db.commit()
    endpoint = "/api/v1/users/me/conversation-summaries"
    result = api.get(endpoint, params={"limit": 1}, headers=auth())
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "private, no-store"
    page = result.json()
    assert page["next_cursor"] is None
    assert page["items"][0]["accommodation_title"] == "Safe room"
    assert page["items"][0]["unread"] is True
    assert "test@example.test" not in page["items"][0]["latest_preview"]
    assert api.get(endpoint, params={"conversation_id": 20}, headers=auth(2)).json()["items"] == []


def test_explicit_link_preserves_listing_and_records_audited_version(api, inventory_engine):
    parent = post_property(api)
    space = create_space(api, parent)
    listing = create_advert(api)
    with Session(inventory_engine) as db:
        db.get(Listing, listing).status = "closed"
        db.commit()
        before = dict(db.execute(select(Listing.__table__)).mappings().one())

    result = link(api, space, listing)
    assert result.status_code == 200, result.text
    assert result.json()["listing_id"] == listing
    assert result.json()["rentable_space_id"] == space
    assert result.headers["etag"] == '"2"'
    assert result.headers["cache-control"] == "private, no-store"
    detail = api.get(f"{SPACES}/{space}", headers=auth()).json()
    assert {key: detail[key] for key in result.json()} == result.json()
    assert detail["rental_state"]["listing_status"] == "closed"
    assert detail["rental_state"]["listing_room_type"] == "single_room"
    assert detail["rental_state"]["listing_monthly_rent"] == "2400.00"
    assert api.get(f"{SPACES}/{space}", headers=auth(2)).status_code == 404
    assert link(api, space, listing, version=None).status_code == 428
    assert link(api, space, listing, version='"1"').status_code == 412
    assert link(api, space, listing, version='"2"').status_code == 409

    spare = create_space(api, parent, space_key="room-2")
    other_advert = create_advert(api)
    assert link(api, spare, listing).status_code == 409
    assert link(api, space, other_advert, version='"2"').status_code == 409
    assert link(api, spare, other_advert, confirmed=False).status_code == 422
    assert link(api, spare, other_advert, landlord_id=2).status_code == 422
    with Session(inventory_engine) as db:
        after = dict(db.execute(select(Listing.__table__).where(Listing.listing_id == listing)).mappings().one())
        assert after == {**before, "rentable_space_id": space}
        assert db.get(Listing, other_advert).rentable_space_id is None
        assert db.get(RentableSpace, spare).row_version == 1
        audit = db.scalars(select(SecurityAuditEvent).where(
            SecurityAuditEvent.action_type == "inventory.listing_linked",
        )).one()
        assert (audit.actor_user_id, audit.resource_id, audit.reason) == (1, str(space), None)


def test_cross_owner_link_and_creation_are_hidden(api):
    parent = post_property(api)
    foreign_parent = post_property(api, user_id=2)
    own_space = create_space(api, parent)
    foreign_space = create_space(api, foreign_parent, owner=2)
    own_advert = create_advert(api)
    foreign_advert = create_advert(api, owner=2)
    assert api.post(link_path(own_space), json={"listing_id": own_advert, "confirmed": True}).status_code == 401
    assert link(api, own_space, own_advert, owner=3).status_code == 403

    for result in (
        link(api, own_space, foreign_advert),
        link(api, foreign_space, own_advert),
        link(api, own_space, 999999),
        api.post(LISTINGS_API, json=listing_input(rentable_space_id=foreign_space), headers=auth()),
    ):
        assert result.status_code == 404
        assert result.json() == {"detail": "Inventory resource not found."}


@pytest.mark.parametrize("state", ["provisional", "archived-space", "archived-property"])
def test_unavailable_space_cannot_be_linked_or_selected(api, inventory_engine, state):
    if state == "provisional":
        space = seed_provisional(inventory_engine)
        version = '"1"'
    else:
        parent = post_property(api)
        space = create_space(api, parent)
        with Session(inventory_engine) as db:
            model, identifier = (Property, parent) if state == "archived-property" else (RentableSpace, space)
            item = db.get(model, identifier)
            item.archived_at = datetime.now()
            item.archived_by_user_id = 1
            db.commit()
        version = '"2"' if state == "archived-space" else '"1"'
    listing = create_advert(api)
    assert link(api, space, listing, version=version).status_code == 409
    response = api.post(LISTINGS_API, json=listing_input(rentable_space_id=space), headers=auth())
    assert response.status_code == 409
    with Session(inventory_engine) as db:
        assert db.get(Listing, listing).rentable_space_id is None
        assert db.scalar(select(func.count()).select_from(Listing)) == 1


def test_reviewed_advertisement_values_create_an_independent_draft(api, inventory_engine):
    source = create_advert(api, title="Legacy source", latitude=-26.12, longitude=28.03)
    parent = post_property(api)
    space = create_space(api, parent)
    with Session(inventory_engine) as db:
        db.get(Listing, source).status = "active"
        db.add_all((
            ListingPhoto(photo_id=10, listing_id=source, url="https://example.test/source.jpg"),
            ListingModeration(moderation_id=1, listing_id=source, admin_id=1, decision="approved"),
            TrustVerificationRequest(
                request_id=1, user_id=1, listing_id=source, verification_type="property_authorization",
                status="approved", evidence_statement="Synthetic source evidence",
            ),
        ))
        db.commit()
        VacancyService(db).create(source, 1, VacancyCreateRequest(availability_date=DAY, monthly_rent=3100), today=DAY)
    owned_endpoint = "/api/v1/users/me/listings"
    source_before = api.get(owned_endpoint, headers=auth()).json()[0]
    assert source_before["status"] == "active"
    assert api.get(owned_endpoint, headers=auth(2)).json() == []
    payload = listing_input(
        title="Different room", description="Edited shared details", deposit_amount="0.00",
        address="Different advertised address", amenities=[], rentable_space_id=space,
    )
    created = api.post(LISTINGS_API, json=payload, headers=auth())
    assert created.status_code == 201, created.text
    body = created.json()
    draft = body["listing_id"]
    assert draft != source and body["status"] == "draft" and body["photos"] == []
    assert body["latitude"] is None and body["longitude"] is None and body["google_place_id"] is None
    assert body["description"] == payload["description"] and body["amenities"] == []
    assert body["address"] == payload["address"] and body["deposit_amount"] == "0.00"
    assert api.get(f"{SPACES}/{space}", headers=auth()).json()["listing_id"] == draft
    assert api.post(LISTINGS_API, json=payload, headers=auth()).status_code == 409
    assert api.get(f"{LISTINGS_API}/{draft}").status_code == 404
    assert next(row for row in api.get(owned_endpoint, headers=auth()).json() if row["listing_id"] == source) == source_before
    with Session(inventory_engine) as db:
        assert db.get(Listing, source).rentable_space_id is None
        assert db.scalars(select(ListingModeration.listing_id)).all() == [source]
        assert db.scalars(select(TrustVerificationRequest.listing_id)).all() == [source]
        assert db.scalars(select(Vacancy.listing_id)).all() == [source]
        assert db.scalars(select(Occupancy.listing_id)).all() == []


def test_opt_in_creation_remains_draft_and_public_contract_unchanged(api, inventory_engine):
    private_address = "27 Synthetic Lane, Parkview, Johannesburg"
    parent = post_property(api, private_address=private_address)
    declarations = []
    for prefix, reference, count in (("Sharing Room", "sh", 5), ("Single Room", "sg", 3)):
        for index in range(1, count + 1):
            room = space_input(name=f"{prefix} {index:02}", space_key=f"{reference}-{index:02}")
            room.pop("confirmed")
            declarations.append(room)
    batch_path = f"{PROPERTIES}/{parent}/rentable-spaces/bulk"
    registered = api.post(batch_path, json={"confirmed": True, "rooms": declarations}, headers=auth())
    assert registered.status_code == 201, registered.text
    rooms = registered.json()["rooms"]
    assert len({room["rentable_space_id"] for room in rooms}) == 8
    assert all(room["listing_id"] is None for room in rooms)
    space = next(room["rentable_space_id"] for room in rooms if room["space_key"] == "sg-02")
    listing = create_advert(api, rentable_space_id=space)
    legacy = create_advert(api)
    assert api.post(LISTINGS_API, json=listing_input(rentable_space_id=space), headers=auth()).status_code == 409
    projection = api.get(f"{SPACES}/{space}", headers=auth())
    assert projection.json()["listing_id"] == listing and projection.headers["etag"] == '"2"'
    assert api.get(LISTINGS_API).json() == []
    with Session(inventory_engine) as db:
        row = db.get(Listing, listing)
        assert row.rentable_space_id == space
        assert db.get(Listing, legacy).rentable_space_id is None
        assert db.scalar(select(func.count()).select_from(ListingModeration)) == 0
        assert db.scalar(select(func.count()).select_from(TrustVerificationRequest)) == 0
        actions = db.scalars(select(SecurityAuditEvent.action_type)).all()
        assert actions.count("listing.created") == 2
        assert actions.count("inventory.listing_linked") == 1
        row.status = "active"
        db.add(ListingModeration(moderation_id=1, listing_id=listing, admin_id=1, decision="approved"))
        db.commit()

    public = api.get(LISTINGS_API).json()
    assert len(public) == 1 and public[0]["listing_id"] == listing
    public_detail = api.get(f"{LISTINGS_API}/{listing}").json()
    private_keys = {
        "property_id", "rentable_space_id", "private_address", "space_key", "landlord_id",
        "active_managed_spaces", "spaces_with_open_vacancies", "spaces_with_current_occupancies",
        "spaces_without_recorded_rental_status",
    }
    for row in (public[0], public_detail, *api.get("/api/v1/users/me/listings", headers=auth()).json()):
        assert not private_keys.intersection(row)
        assert private_address not in str(row)
    summary = api.get(f"{PROPERTIES}/{parent}/summary", headers=auth()).json()
    assert summary["active_managed_spaces"] == 8
    assert summary["linked_spaces"] == 1
    assert summary["unlinked_spaces"] == 7
    assert summary["spaces_with_open_vacancies"] == summary["spaces_with_current_occupancies"] == 0

    # A separate HTTP client has no registration form state. These values come from
    # database-backed routes and explicitly show the current persistence boundary.
    next_room = next(room["rentable_space_id"] for room in rooms if room["space_key"] == "sg-03")
    with TestClient(api.app) as returning:
        assert returning.get(f"{PROPERTIES}/{parent}").status_code == 401
        property_read = returning.get(f"{PROPERTIES}/{parent}", headers=auth())
        assert property_read.status_code == 200
        assert property_read.json()["private_address"] == private_address
        assert property_read.json()["area_id"] == 1
        assert "facilities" not in property_read.json()
        assert "google_place_id" not in property_read.json()
        room_read = returning.get(f"{SPACES}/{next_room}", headers=auth())
        assert room_read.status_code == 200
        assert room_read.json()["space_key"] == "sg-03"
        assert room_read.json()["listing_id"] is None
        assert room_read.json()["rental_state"]["listing_monthly_rent"] is None
        assert "defaults" not in room_read.json()
        assert returning.get(f"{PROPERTIES}/{parent}", headers=auth(2)).status_code == 404
        assert returning.get(f"{SPACES}/{next_room}", headers=auth(2)).status_code == 404

    with Session(inventory_engine) as db:
        assert db.scalar(select(func.count()).select_from(NotificationOutboxEvent)) == 0
    assert api.patch(f"{LISTINGS_API}/{legacy}", json={"rentable_space_id": space}, headers=auth()).status_code == 422


@pytest.mark.parametrize("new_listing", [False, True])
def test_link_or_create_rolls_back_listing_space_version_and_audit(api, inventory_engine, new_listing):
    space_id = create_space(api, post_property(api))
    existing = create_advert(api)
    with Session(inventory_engine) as db:
        def fail_commit(_session):
            raise SQLAlchemyError("synthetic commit failure")

        event.listen(db, "before_commit", fail_commit, once=True)
        with pytest.raises(SQLAlchemyError):
            if new_listing:
                LandlordListingService(db).create_listing(
                    1, ListingCreateRequest.model_validate(listing_input()), rentable_space_id=space_id,
                )
            else:
                InventoryService(db).link_listing(1, space_id, 1, ListingLinkRequest(
                    listing_id=existing, confirmed=True,
                ))
        assert db.get(Listing, existing).rentable_space_id is None
        assert db.get(RentableSpace, space_id).row_version == 1
        assert db.scalar(select(func.count()).select_from(Listing)) == 1
        assert db.scalars(select(SecurityAuditEvent.action_type)).all() == ["listing.created"]


@pytest.mark.parametrize("new_listing", [False, True])
def test_database_uniqueness_remains_final_guard(api, inventory_engine, new_listing, monkeypatch):
    space = create_space(api, post_property(api))
    winner = create_advert(api, rentable_space_id=space)
    contender = create_advert(api)

    def ignore_claim_check(service, _landlord_id, space_id, **_kwargs):
        return service._db.get(RentableSpace, space_id)

    monkeypatch.setattr(InventoryService, "lock_unlinked_space_for_listing", ignore_claim_check)
    with Session(inventory_engine) as db:
        with pytest.raises(InventoryConflictError, match="already has a canonical listing"):
            if new_listing:
                LandlordListingService(db).create_listing(
                    1, ListingCreateRequest.model_validate(listing_input()), rentable_space_id=space,
                )
            else:
                InventoryService(db).link_listing(1, space, 2, ListingLinkRequest(
                    listing_id=contender, confirmed=True,
                ))
        assert db.get(Listing, winner).rentable_space_id == space
        assert db.get(Listing, contender).rentable_space_id is None
        assert db.get(RentableSpace, space).row_version == 2
        assert db.scalar(select(func.count()).select_from(Listing)) == 2


def test_assistant_confirmation_does_not_use_space_id_from_workflow(api, inventory_engine):
    space = create_space(api, post_property(api))
    with Session(inventory_engine) as db:
        db.add(AssistantConversation(
            conversation_id=700, owner_user_id=1, assistant_role="landlord",
            workflow_state={"draft": listing_input(rentable_space_id=space), "amenities_answered": True},
        ))
        db.commit()
        conversation, listing = AssistantService(db, get_settings()).confirm_listing(700, 1)
        assert listing.status == "draft"
        assert conversation.workflow_state["created_listing_id"] == listing.listing_id
        assert db.get(Listing, listing.listing_id).rentable_space_id is None
        assert db.get(RentableSpace, space).row_version == 1


def test_sibling_vacancies_fill_and_reopen_on_existing_inventory(api, inventory_engine):
    parent = post_property(api)
    first_space = create_space(api, parent)
    second_space = create_space(api, parent, space_key="room-2")
    first_listing = create_advert(api, rentable_space_id=first_space)
    second_listing = create_advert(api, rentable_space_id=second_space)
    with Session(inventory_engine) as db:
        for index, listing_id in enumerate((first_listing, second_listing), start=1):
            db.get(Listing, listing_id).status = "active"
            db.add(ListingModeration(
                moderation_id=index, listing_id=listing_id, admin_id=1, decision="approved",
            ))
        db.add(TrustVerificationRequest(
            request_id=1, user_id=1, listing_id=first_listing,
            verification_type="property_authorization", status="approved",
            evidence_statement="Synthetic evidence",
        ))
        db.add(TenantRentalProfile(
            tenant_id=3, minimum_budget=2000, maximum_budget=4000,
            preferred_room_type="single_room", expected_move_in_date=DAY,
            expected_duration_months=12, participation_status="active",
            consent_version=TenantRentalProfileService.CURRENT_CONSENT_VERSION,
            consented_at=datetime(2026, 12, 1), preferred_locations=[db.get(Area, 1)],
        ))
        db.commit()
        service = VacancyService(db)
        terms = VacancyCreateRequest(availability_date=DAY, monthly_rent=3100)
        first = service.create(first_listing, 1, terms, today=DAY)
        second = service.create(second_listing, 1, terms, today=DAY)
        assert first.status == second.status == "upcoming"
        service.open(first.vacancy_id, 1, today=DAY)
        service.open(second.vacancy_id, 1, today=DAY)

        matches = VacancyMatchingService(db).find_for_tenant(
            3, limit=10, offset=0, today=DAY, now=datetime(2026, 12, 7, 12),
        )
        by_listing = {item.listing_id: item for item in matches.items}
        assert set(by_listing) == {first_listing, second_listing}
        assert by_listing[first_listing].landlord_trust.property_authorization_status == "verified"
        assert by_listing[second_listing].landlord_trust.property_authorization_status == "unverified"
        exposure = db.get(VacancyMatchExposure, by_listing[first_listing].match_exposure_id)
        assert exposure.vacancy_id == first.vacancy_id

        first_request = ContactRequest(
            request_id=1, tenant_id=3, listing_id=first_listing, vacancy_id=first.vacancy_id,
            match_exposure_id=exposure.exposure_id, status="pending",
        )
        sibling_request = ContactRequest(
            request_id=2, tenant_id=3, listing_id=second_listing, vacancy_id=second.vacancy_id,
            status="pending",
        )
        db.add_all((first_request, sibling_request))
        db.flush()
        lead = Lead(
            contact_request_id=first_request.request_id, tenant_id=3, landlord_id=1,
            listing_id=first_listing, vacancy_id=first.vacancy_id, stage="INTERESTED",
            dispute_status="open", billing_eligible=False,
        )
        db.add(lead)
        db.commit()

        fill = VacancyCompletionRequest(tenant_id=3, move_in_date=DAY, lead_id=lead.lead_id)
        with pytest.raises(VacancyStateError, match="open dispute"):
            service.complete(first.vacancy_id, 1, fill)
        assert db.scalar(select(func.count()).select_from(Occupancy)) == 0
        assert first_request.status == "pending"
        lead.dispute_status = "resolved"
        db.commit()

        completed = service.complete(first.vacancy_id, 1, fill)
        assert completed.occupancy.listing_id == first_listing
        assert completed.occupancy.vacancy_id == first.vacancy_id
        assert completed.occupancy.monthly_rent == 3100
        assert first_request.status == "closed"
        assert first_request.match_exposure_id == exposure.exposure_id
        assert lead.stage == "RENTED" and not lead.billing_eligible
        assert sibling_request.status == "pending"
        assert db.get(Vacancy, second.vacancy_id).status == "open"
        assert db.get(Listing, first_listing).availability_status == "occupied"
        assert db.get(Listing, second_listing).availability_status == "available"

        # A historical move-out is fixture data. It does not schedule an opening.
        occupancy = db.get(Occupancy, completed.occupancy.occupancy_id)
        occupancy.move_out_date = DAY + timedelta(days=1)
        db.commit()
        assert service.expire_due_vacancies(now=datetime(2026, 12, 9)) == 0
        assert db.scalar(select(func.count()).select_from(Vacancy)) == 2
        reopened = service.create(first_listing, 1, terms, today=DAY)
        assert reopened.status == "upcoming" and reopened.vacancy_id != first.vacancy_id
        assert db.get(Listing, first_listing).availability_status == "occupied"
        service.open(reopened.vacancy_id, 1, today=DAY)
        assert db.get(Listing, first_listing).rentable_space_id == first_space
        assert db.get(Listing, second_listing).rentable_space_id == second_space
        assert db.get(Vacancy, first.vacancy_id).status == "filled"
        assert db.get(Occupancy, occupancy.occupancy_id).vacancy_id == first.vacancy_id
        assert db.scalar(select(func.count()).select_from(Listing)) == 2
        assert db.scalar(select(func.count()).select_from(RentableSpace)) == 2
        events = db.execute(select(NotificationOutboxEvent.event_type, NotificationOutboxEvent.vacancy_id)).all()
        assert ("vacancy_available", first.vacancy_id) in events
        assert ("vacancy_available", second.vacancy_id) in events
        assert ("vacancy_filled", first.vacancy_id) in events
        assert ("vacancy_available", reopened.vacancy_id) in events
        assert any(kind == "enquiry_updated" for kind, _ in events)
