from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead, LeadStageHistory
from app.models.listing import Listing, ListingPhoto
from app.models.listing_moderation import ListingModeration
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.report import Report
from app.models.security_audit import SecurityAuditEvent
from app.models.trust_verification import TrustVerificationRequest
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.report import ReportCreateRequest
from app.schemas.vacancy import VacancyCreateRequest
from app.services.contact_request_service import ContactRequestListingUnavailableError, ContactRequestService
from app.services.inventory_service import InventoryService
from app.services.landlord_listing_service import LandlordListingService, ListingStateError
from app.services.lead_service import LeadService, LeadStateError
from app.services.listing_moderation_service import ListingModerationService, ModerationStateError
from app.services.report_service import ReportService, ReportStateError
from app.services.vacancy_service import VacancyConflictError, VacancyService

from test_core_inventory_api import PROPERTIES, SPACES, api, auth, inventory_engine, post_property, seed_provisional
from test_inventory_listing_integration import create_space


PORTFOLIO = "/api/v1/users/me/inventory/summary"


@pytest.fixture
def lifecycle_enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "inventory_lifecycle_enabled", True)


def transition(api, path, version=1, owner=1, confirmed=True):
    headers = auth(owner, **({"If-Match": f'"{version}"'} if version is not None else {}))
    return api.post(path, json={"confirmed": confirmed}, headers=headers)


def blockers(response):
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "inventory_lifecycle_conflict"
    assert all(item["message"] for item in detail["blockers"])
    return {item["code"] for item in detail["blockers"]}


def add_listing(db, space=None, *, listing_id=100, status="closed", availability="available"):
    listing = Listing(
        listing_id=listing_id, landlord_id=1, rentable_space_id=space, area_id=1,
        title="Synthetic room", description="Synthetic description", room_type="single_room",
        monthly_rent=2400, deposit_amount=900, address="Synthetic advert address",
        date_available=date.today(), status=status, availability_status=availability,
    )
    db.add(listing)
    db.flush()
    return listing


def add_vacancy(db, listing_id=100, *, status="filled"):
    now = datetime.now()
    vacancy = Vacancy(
        listing_id=listing_id, status=status, availability_date=date.today(), monthly_rent=2400,
        created_at=now, completed_at=now if status in {"filled", "cancelled", "expired"} else None,
    )
    db.add(vacancy)
    db.flush()
    return vacancy


def add_occupancy(db, vacancy, *, move_in_offset=-2, move_out_offset=None):
    today = date.today()
    db.add(Occupancy(
        vacancy_id=vacancy.vacancy_id, listing_id=vacancy.listing_id, tenant_id=3,
        move_in_date=today + timedelta(days=move_in_offset), monthly_rent=2400,
        move_out_date=today + timedelta(days=move_out_offset) if move_out_offset is not None else None,
    ))


def add_enquiry(db, *, status="closed"):
    request = ContactRequest(
        request_id=1, listing_id=100, tenant_id=3, status=status,
        closed_at=datetime.now() if status == "closed" else None,
        closure_reason="Synthetic closure" if status == "closed" else None,
    )
    db.add(request)
    db.flush()
    return request


def add_lead(db, request, *, stage="RENTED", dispute="none"):
    lead = Lead(
        listing_id=100, landlord_id=1, tenant_id=3, contact_request_id=request.request_id,
        stage=stage, dispute_status=dispute, billing_eligible=False,
    )
    db.add(lead)
    db.flush()
    return lead


def snapshot(db, models):
    return {model.__name__: db.execute(select(model.__table__)).all() for model in models}


def test_archives_and_restores_without_touching_history(api, inventory_engine, lifecycle_enabled):
    property_id = post_property(api)
    space = create_space(api, property_id)
    with Session(inventory_engine) as db:
        add_listing(db, space)
        vacancy = add_vacancy(db)
        add_occupancy(db, vacancy, move_out_offset=0)
        enquiry = add_enquiry(db)
        lead = add_lead(db, enquiry)
        exposure = VacancyMatchExposure(
            tenant_id=3, vacancy_id=vacancy.vacancy_id, exposure_date=date.today(),
        )
        db.add(exposure)
        db.flush()
        enquiry.vacancy_id = vacancy.vacancy_id
        enquiry.match_exposure_id = exposure.exposure_id
        lead.vacancy_id = vacancy.vacancy_id
        lead.billing_eligible = True
        db.add_all([
            ListingPhoto(photo_id=1, listing_id=100, url="https://example.test/fixture.jpg"),
            ListingModeration(moderation_id=1, listing_id=100, admin_id=1, decision="approved"),
            TrustVerificationRequest(
                request_id=1, user_id=1, listing_id=100, verification_type="property_authorization",
                status="approved", evidence_statement="Synthetic evidence",
            ),
            VacancyLifecycleEvent(
                vacancy_id=vacancy.vacancy_id, event_type="filled",
                previous_status="open", new_status="filled", actor_type="user", actor_user_id=1,
            ),
            ContactRequestHistory(request_id=enquiry.request_id, from_status="approved", to_status="closed"),
            LeadStageHistory(lead_id=lead.lead_id, from_stage="INTERESTED", to_stage="RENTED", actor_user_id=1),
            Report(lead_id=lead.lead_id, tenant_id=3, reason="inaccurate_info", status="resolved"),
        ])
        db.commit()
        kept = (
            Listing, ListingPhoto, Vacancy, VacancyLifecycleEvent, Occupancy, ContactRequest,
            ContactRequestHistory, Lead, LeadStageHistory, Report, ListingModeration,
            TrustVerificationRequest, VacancyMatchExposure, NotificationOutboxEvent,
        )
        before = snapshot(db, kept)

    property_path = f"{PROPERTIES}/{property_id}"
    space_path = f"{SPACES}/{space}"
    assert api.get(f"{space_path}/archive-eligibility", headers=auth()).json() == {
        "eligible": True, "blockers": [],
    }
    assert blockers(transition(api, f"{property_path}/archive")) == {"active_child_spaces"}
    archived_space = transition(api, f"{space_path}/archive")
    assert archived_space.status_code == 200, archived_space.text
    assert archived_space.headers["etag"] == '"2"'
    assert archived_space.headers["cache-control"] == "private, no-store"
    assert archived_space.json()["archived_at"]
    assert archived_space.json()["listing_id"] == 100
    assert archived_space.json()["space_key"] == "room-1"
    assert transition(api, f"{space_path}/archive").status_code == 412
    assert blockers(transition(api, f"{space_path}/archive", 2)) == {"already_archived"}

    archived_property = transition(api, f"{property_path}/archive")
    assert archived_property.status_code == 200, archived_property.text
    assert archived_property.json()["private_address"] == "Private fixture address"
    assert blockers(transition(api, f"{space_path}/restore", 2)) == {"archived_parent"}
    assert blockers(transition(api, f"{property_path}/archive", 2)) == {"already_archived"}
    assert transition(api, f"{property_path}/restore", 2).headers["etag"] == '"3"'
    assert api.get(space_path, headers=auth()).json()["archived_at"]
    restored_space = transition(api, f"{space_path}/restore", 2)
    assert restored_space.status_code == 200, restored_space.text
    assert restored_space.headers["etag"] == '"3"'
    assert restored_space.json()["archived_at"] is None
    assert restored_space.json()["property_id"] == property_id
    assert restored_space.json()["space_key"] == "room-1"
    assert restored_space.json()["listing_id"] == 100
    assert transition(api, f"{space_path}/restore", 2).status_code == 412
    assert blockers(transition(api, f"{space_path}/restore", 3)) == {"already_active"}
    assert blockers(transition(api, f"{property_path}/restore", 3)) == {"already_active"}

    with Session(inventory_engine) as db:
        assert snapshot(db, kept) == before
        audits = db.scalars(select(SecurityAuditEvent).where(
            SecurityAuditEvent.action_type.in_(("inventory.archived", "inventory.restored")),
        ).order_by(SecurityAuditEvent.event_id)).all()
        assert [(row.resource_type, row.action_type) for row in audits] == [
            ("rentable_space", "inventory.archived"), ("property", "inventory.archived"),
            ("property", "inventory.restored"), ("rentable_space", "inventory.restored"),
        ]
        assert all(row.actor_user_id == 1 and row.reason is None for row in audits)
        assert db.get(Property, property_id).archived_by_user_id is None
        assert db.get(RentableSpace, space).archived_by_user_id is None


@pytest.mark.parametrize(("state", "expected"), [
    ("active", "active_listing"), ("pending", "pending_listing"),
    ("upcoming", "upcoming_vacancy"), ("open", "open_vacancy"), ("paused", "paused_vacancy"),
    ("ongoing", "ongoing_occupancy"), ("future", "future_occupancy"),
    ("pending_enquiry", "unresolved_enquiry"), ("approved_enquiry", "unresolved_enquiry"),
    ("open_lead", "unresolved_lead"), ("open_lead_dispute", "unresolved_dispute"),
    ("under_review_report", "unresolved_dispute"), ("taken", "reconciliation_required"),
    ("reserved", "reconciliation_required"), ("provisional", "reconciliation_required"),
    ("missing_occupancy", "reconciliation_required"),
])
def test_archive_blockers(api, inventory_engine, lifecycle_enabled, state, expected):
    space = (
        seed_provisional(inventory_engine) if state == "provisional"
        else create_space(api, post_property(api))
    )
    with Session(inventory_engine) as db:
        status = state if state in {"active", "pending", "taken"} else "closed"
        add_listing(db, space, status=status, availability="reserved" if state == "reserved" else "available")
        if state in {"upcoming", "open", "paused"}:
            add_vacancy(db, status=state)
        if state == "missing_occupancy":
            add_vacancy(db)
        if state in {"ongoing", "future"}:
            add_occupancy(db, add_vacancy(db), move_in_offset=1 if state == "future" else 0)
        if state.endswith("_enquiry"):
            add_enquiry(db, status=state.split("_")[0])
        if state in {"open_lead", "open_lead_dispute", "under_review_report"}:
            lead = add_lead(
                db, add_enquiry(db), stage="NEW" if state == "open_lead" else "RENTED",
                dispute="open" if state == "open_lead_dispute" else "none",
            )
            if state == "under_review_report":
                db.add(Report(lead_id=lead.lead_id, tenant_id=3, reason="inaccurate_info", status="under_review"))
        db.commit()
    path = f"{SPACES}/{space}"
    preview = api.get(f"{path}/archive-eligibility", headers=auth()).json()
    assert preview["eligible"] is False
    assert {item["code"] for item in preview["blockers"]} == {expected}
    assert blockers(transition(api, f"{path}/archive")) == {expected}
    with Session(inventory_engine) as db:
        assert db.get(RentableSpace, space).row_version == 1
        assert db.get(RentableSpace, space).archived_at is None


def test_owner_scope_confirmation_and_version_requirements(api, lifecycle_enabled):
    property_id = post_property(api)
    space = create_space(api, property_id)
    for path in (f"{PROPERTIES}/{property_id}", f"{SPACES}/{space}"):
        for operation in ("archive", "restore"):
            url = f"{path}/{operation}"
            assert api.post(url, json={"confirmed": True}, headers={"If-Match": '"1"'}).status_code == 401
            assert api.post(url, json={"confirmed": True}, headers={
                "Authorization": "Bearer invalid", "If-Match": '"1"',
            }).status_code == 401
            assert transition(api, url, owner=3).status_code == 403
            assert transition(api, url, owner=2).status_code == 404
            assert transition(api, url, version=None).status_code == 428
            assert transition(api, url, version=2).status_code == 412
            assert transition(api, url, confirmed=False).status_code == 422
            assert transition(api, url, confirmed="true").status_code == 422
            assert api.post(url, json={"confirmed": True}, headers=auth(**{"If-Match": '*'})).status_code == 422
    assert api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth(2)).status_code == 404
    path = f"{SPACES}/{space}/archive-eligibility"
    assert api.get(path, headers=auth(2)).status_code == 404
    assert api.get(path, headers=auth(3)).status_code == 403
    assert api.get(PORTFOLIO, headers=auth(3)).status_code == 403


def test_gate_defaults_off_and_owner_reads_work(api, monkeypatch):
    monkeypatch.delenv("INVENTORY_LIFECYCLE_ENABLED", raising=False)
    assert not Settings(database_url="sqlite:///:memory:", _env_file=None).inventory_lifecycle_enabled
    monkeypatch.setattr(get_settings(), "inventory_lifecycle_enabled", False)
    property_id = post_property(api)
    assert transition(api, f"{PROPERTIES}/{property_id}/archive").status_code == 503
    assert api.get(PORTFOLIO, headers=auth()).json()["active_properties"] == 1


@pytest.mark.parametrize("archive", [True, False])
def test_lifecycle_rolls_back_metadata_and_audit_together(api, inventory_engine, lifecycle_enabled, archive):
    property_id = post_property(api)
    if not archive:
        assert transition(api, f"{PROPERTIES}/{property_id}/archive").status_code == 200
    version = 1 if archive else 2
    with Session(inventory_engine) as db:
        before = snapshot(db, (Property, SecurityAuditEvent))
        def fail_commit(_session):
            raise SQLAlchemyError("Synthetic failure after flush")

        event.listen(db, "before_commit", fail_commit, once=True)
        with pytest.raises(SQLAlchemyError):
            InventoryService(db).transition_property(1, property_id, version, archive=archive)
        assert snapshot(db, (Property, SecurityAuditEvent)) == before


def test_summaries_count_unique_spaces_and_exclude_unlinked_adverts(api, inventory_engine, lifecycle_enabled):
    property_id = post_property(api)
    space_ids = [create_space(api, property_id, space_key=f"room-{i}") for i in range(5)]
    other = post_property(api)
    assert transition(api, f"{PROPERTIES}/{other}/archive").status_code == 200
    foreign = post_property(api, user_id=2)
    create_space(api, foreign, owner=2)
    provisional = seed_provisional(inventory_engine)
    assert transition(api, f"{SPACES}/{space_ids[4]}/archive").status_code == 200
    with Session(inventory_engine) as db:
        for index, space in enumerate([*space_ids[:3], provisional, None], start=100):
            add_listing(db, space, listing_id=index)
        for index, status in enumerate(("open", "upcoming", "paused"), start=100):
            add_vacancy(db, index, status=status)
        add_occupancy(db, add_vacancy(db, 100))
        add_vacancy(db, 100, status="cancelled")
        add_vacancy(db, 104, status="open")
        db.commit()

    result = api.get(PORTFOLIO, headers=auth())
    assert result.headers["cache-control"] == "private, no-store"
    assert result.json() == {
        "property_id": None, "active_properties": 1, "archived_properties": 1, "total_spaces": 6,
        "active_managed_spaces": 5, "archived_spaces": 1, "provisional_spaces": 1,
        "linked_spaces": 4, "unlinked_spaces": 2, "spaces_with_open_vacancies": 1,
        "spaces_with_upcoming_vacancies": 1, "spaces_with_paused_vacancies": 1,
        "spaces_with_current_occupancies": 1, "spaces_without_active_vacancy": 3,
        "spaces_without_recorded_rental_status": 2,
        "spaces_requiring_reconciliation": 1,
        "unmapped_legacy_listings": 1, "invalid_listing_links": 0, "reconciliation_incomplete": True,
    }
    summary = api.get(f"{PROPERTIES}/{property_id}/summary", headers=auth()).json()
    assert summary["total_spaces"] == 5
    assert summary["property_id"] == property_id
    assert summary["archived_properties"] == summary["provisional_spaces"] == 0
    assert summary["spaces_with_current_occupancies"] == 1
    assert summary["spaces_without_active_vacancy"] == 2
    assert summary["spaces_without_recorded_rental_status"] == 1
    cards = api.get(PROPERTIES, params={"space_counts": True, "archived": False}, headers=auth()).json()["items"]
    assert cards[0]["space_counts"]["spaces_without_recorded_rental_status"] == 1
    with Session(inventory_engine) as db:
        add_occupancy(db, add_vacancy(db, 103), move_in_offset=30)
        db.commit()
    future = api.get(PORTFOLIO, headers=auth()).json()
    assert future["spaces_with_current_occupancies"] == 1
    assert future["spaces_without_recorded_rental_status"] == 1


def test_group_status_requires_a_current_open_vacancy_and_public_moderation(api, inventory_engine):
    property_id = post_property(api)
    ids = [create_space(api, property_id, space_key=f"group-status-{i}") for i in range(5)]
    with Session(inventory_engine) as db:
        for listing_id, space in enumerate(ids[:4], 100):
            add_listing(db, space, listing_id=listing_id, status="active")
        add_vacancy(db, 100, status="open")
        expired = add_vacancy(db, 101, status="open")
        expired.availability_date = date.today() - timedelta(days=1)
        expired.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        add_occupancy(db, add_vacancy(db, 102))
        for listing_id in (100, 101, 102):
            db.add(ListingModeration(moderation_id=listing_id, listing_id=listing_id, admin_id=1, decision="approved"))
        db.commit()

    result = api.get(SPACES, params={"property_id": property_id, "management_status": True}, headers=auth())
    assert result.status_code == 200, result.text
    states = [room["rental_state"] for room in result.json()["items"]]
    assert [state["confirmed_vacant"] for state in states] == [True, False, False, False, False]
    assert [state["publicly_advertised"] for state in states] == [True, False, False, False, False]
    assert states[2]["current_occupancy"] is True
    assert states[4]["current_occupancy"] is None
    assert api.get(SPACES, params={"property_id": property_id, "management_status": True}, headers=auth(2)).status_code == 404


def test_property_archive_rejects_archived_child_workflow_drift(api, inventory_engine, lifecycle_enabled):
    property_id = post_property(api)
    space = create_space(api, property_id)
    with Session(inventory_engine) as db:
        add_listing(db, space)
        db.commit()
    assert transition(api, f"{SPACES}/{space}/archive").status_code == 200
    with Session(inventory_engine) as db:
        # Simulate a legacy writer bypassing the lifecycle protocol.
        db.get(Listing, 100).status = "active"
        db.commit()
    assert blockers(transition(api, f"{PROPERTIES}/{property_id}/archive")) == {"property_integrity_issue"}
    assert api.get(PORTFOLIO, headers=auth()).json()["spaces_requiring_reconciliation"] == 1


def test_workflow_guards_apply_when_mutation_gate_is_turned_off(
    api, inventory_engine, lifecycle_enabled, monkeypatch,
):
    space = create_space(api, post_property(api))
    with Session(inventory_engine) as db:
        add_listing(db, space, status="draft")
        add_listing(db, listing_id=101)
        lead = add_lead(db, add_enquiry(db))
        lead_id = lead.lead_id
        db.commit()
    assert transition(api, f"{SPACES}/{space}/archive").status_code == 200
    monkeypatch.setattr(get_settings(), "inventory_lifecycle_enabled", False)
    changes = VacancyCreateRequest(availability_date=date.today(), monthly_rent=2400)
    response = api.post("/api/v1/listings/100/vacancies", json=changes.model_dump(mode="json"), headers=auth())
    assert response.status_code == 409
    assert "Restore" in response.json()["detail"]
    with Session(inventory_engine) as db:
        with pytest.raises(ListingStateError, match="Restore"):
            LandlordListingService(db).submit_listing(1, 100)
        with pytest.raises(ModerationStateError, match="Restore"):
            ListingModerationService(db).restore_listing(100, 1, "Fixture")
        with pytest.raises(VacancyConflictError, match="Restore"):
            VacancyService(db).create(100, 1, changes)
        with pytest.raises(ContactRequestListingUnavailableError, match="Listing is not available"):
            ContactRequestService(db).create_request(3, 100)
        with pytest.raises(LeadStateError, match="Restore"):
            LeadService(db).update_for_landlord(lead_id, 1, "CONTACTED", None)
        with pytest.raises(ReportStateError, match="Restore"):
            ReportService(db).submit_report(3, ReportCreateRequest(
                target="lead", lead_id=lead_id, reason="inaccurate_info", details="Synthetic dispute details",
            ))
        assert VacancyService(db).create(101, 1, changes).status == "upcoming"

