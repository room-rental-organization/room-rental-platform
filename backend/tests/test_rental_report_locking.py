from datetime import datetime
from unittest.mock import Mock

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.admin_permission import AdminPermissionGrant
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead
from app.models.listing import Listing
from app.models.report import Report, ReportHistory
from app.models.role import Role
from app.models.security_audit import SecurityAuditEvent
from app.models.user_role import UserRole
from app.models.vacancy import Occupancy, Vacancy
from app.services import report_service
from app.services.lead_service import LeadService
from app.services.report_service import ReportService, ReportStateError

from test_core_inventory_api import api, auth, inventory_engine, post_property, seed_provisional
from test_inventory_lifecycle import add_enquiry, add_lead, add_listing, add_occupancy, add_vacancy, snapshot
from test_inventory_listing_integration import create_space


def seed_report(api, engine, *, inventory="confirmed", status="open", target="lead"):
    property_id = None
    if inventory in {"confirmed", "archived"}:
        property_id = post_property(api)
        room_id = create_space(api, property_id)
    elif inventory == "provisional":
        room_id = seed_provisional(engine)
    else:
        room_id = None

    with Session(engine) as db:
        db.add(Role(role_id=3, name="admin"))
        db.flush()
        db.add(UserRole(user_id=2, role_id=3))
        db.add_all(
            AdminPermissionGrant(user_id=2, permission=permission)
            for permission in ("reports.manage", "reports.resolve")
        )
        listing = add_listing(db, room_id)
        lead = add_lead(db, add_enquiry(db), dispute="open")
        add_occupancy(db, add_vacancy(db), move_out_offset=-1)
        if inventory == "archived":
            for record in (db.get(Property, property_id), db.get(RentableSpace, room_id)):
                record.archived_at = datetime.now()
                record.archived_by_user_id = 1
        report = Report(
            lead_id=lead.lead_id if target == "lead" else None,
            listing_id=listing.listing_id if target == "listing" else None,
            target_user_id=1 if target == "user" else None,
            tenant_id=3,
            admin_id=2 if status == "under_review" else None,
            reason="inaccurate_info",
            status=status,
        )
        db.add(report)
        db.flush()
        report_id, lead_id = report.report_id, lead.lead_id
        db.commit()
    return report_id, lead_id


def admin_action(api, report_id, action, headers):
    endpoint = f"/api/v1/admin/reports/{report_id}/{action}"
    if action == "assign":
        return api.post(endpoint, headers=headers)
    return api.post(endpoint, headers=headers, json={"note": "  Reviewed the record.  "})


@pytest.mark.parametrize(
    ("action", "initial", "final", "history_action"),
    [
        ("assign", "open", "under_review", "assigned"),
        ("resolve", "under_review", "resolved", "resolved"),
        ("dismiss", "under_review", "dismissed", "dismissed"),
    ],
)
def test_admin_rental_report_transitions_use_workflow_lock_order(
    api, inventory_engine, action, initial, final, history_action,
):
    report_id, lead_id = seed_report(api, inventory_engine, status=initial)
    protected = (Property, RentableSpace, Listing, Lead, Vacancy, Occupancy)
    with Session(inventory_engine) as db:
        before = snapshot(db, protected)

    statements = []

    def record_statement(state):
        if state.session.get_bind() is inventory_engine and state.is_select:
            statements.append(str(state.statement.compile(dialect=postgresql.dialect())))

    event.listen(Session, "do_orm_execute", record_statement)
    try:
        response = admin_action(api, report_id, action, auth(2))
    finally:
        event.remove(Session, "do_orm_execute", record_statement)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == final
    locks = [sql.split("FOR UPDATE OF ", 1)[1].strip() for sql in statements if "FOR UPDATE" in sql]
    assert locks == ["properties", "rentable_spaces", "listings", "report"]
    discovery, reread = [
        index for index, sql in enumerate(statements)
        if "FROM report LEFT OUTER JOIN leads" in sql
    ]
    property_lock = next(index for index, sql in enumerate(statements) if "FOR UPDATE OF properties" in sql)
    report_lock = next(index for index, sql in enumerate(statements) if "FOR UPDATE OF report" in sql)
    assert discovery < property_lock < report_lock < reread
    assert sum(
        "FROM admin_permission_grants" in sql and index > reread
        for index, sql in enumerate(statements)
    ) == 1

    with Session(inventory_engine) as db:
        assert snapshot(db, protected) == before
        assert db.get(Lead, lead_id).dispute_status == "open"
        history = db.scalars(select(ReportHistory).where(ReportHistory.report_id == report_id)).one()
        assert (history.action, history.actor_user_id) == (history_action, 2)
        assert history.note == (None if action == "assign" else "Reviewed the record.")
        audits = db.scalars(select(SecurityAuditEvent.action_type).where(
            SecurityAuditEvent.resource_type == "report",
            SecurityAuditEvent.resource_id == str(report_id),
        )).all()
        assert audits == (["report.assigned"] if action == "assign" else [])


@pytest.mark.parametrize("inventory", ["archived", "provisional", "unlinked"])
def test_historical_report_remediation_uses_shared_guard(api, inventory_engine, monkeypatch, inventory):
    report_id, _ = seed_report(api, inventory_engine, inventory=inventory, status="under_review")
    guarded = Mock(wraps=report_service.lock_listing_workflow)
    monkeypatch.setattr(report_service, "lock_listing_workflow", guarded)

    response = admin_action(api, report_id, "resolve", auth(2))

    assert response.status_code == 200, response.text
    guarded.assert_called_once()
    assert guarded.call_args.args[1] == 100
    assert guarded.call_args.kwargs["allow_archived"] is True


@pytest.mark.parametrize("target", ["listing", "user"])
def test_non_rental_reports_skip_inventory_guard(api, inventory_engine, monkeypatch, target):
    report_id, _ = seed_report(api, inventory_engine, target=target)
    guarded = Mock()
    monkeypatch.setattr(report_service, "lock_listing_workflow", guarded)

    assert admin_action(api, report_id, "assign", auth(2)).status_code == 200
    assert admin_action(api, report_id, "dismiss", auth(2)).status_code == 200
    guarded.assert_not_called()


@pytest.mark.parametrize("changed", ["lead", "listing", "status"])
def test_report_transition_rereads_and_rolls_back_after_a_change(api, inventory_engine, monkeypatch, changed):
    report_id, lead_id = seed_report(api, inventory_engine)
    other_room = create_space(api, post_property(api)) if changed == "listing" else None
    guard = report_service.lock_listing_workflow
    guard_calls = []

    def change_after_guard(db, listing_id, *args, **kwargs):
        guard_calls.append(listing_id)
        guard(db, listing_id, *args, **kwargs)
        if changed == "listing":
            add_listing(db, other_room, listing_id=101)
            db.execute(update(Lead).where(Lead.lead_id == lead_id).values(listing_id=101))
        else:
            values = {"lead_id": None, "target_user_id": 1} if changed == "lead" else {"status": "resolved"}
            db.execute(
                update(Report).where(Report.report_id == report_id)
                .values(**values).execution_options(synchronize_session=False),
            )

    monkeypatch.setattr(report_service, "lock_listing_workflow", change_after_guard)
    revalidate = Mock()
    with Session(inventory_engine) as db:
        cached = db.get(Report, report_id)
        assert cached.status == "open"
        with pytest.raises(ReportStateError, match="unassigned open" if changed == "status" else "association changed"):
            ReportService(db).assign_to_self(report_id, 2, revalidate_admin=revalidate)
        assert not db.in_transaction()
        assert db.get(Report, report_id).status == "open"
        assert db.get(Report, report_id).lead_id == lead_id
        assert db.get(Lead, lead_id).listing_id == 100
        assert db.get(Listing, 101) is None
        assert db.scalar(select(ReportHistory)) is None
    assert guard_calls == [100]


@pytest.mark.parametrize("action", ["assign", "resolve", "dismiss"])
def test_report_actions_recheck_permission_before_writing(api, inventory_engine, monkeypatch, action):
    initial = "open" if action == "assign" else "under_review"
    report_id, _ = seed_report(api, inventory_engine, status=initial)
    guard = report_service.lock_listing_workflow
    guarded = Mock(wraps=guard)
    monkeypatch.setattr(report_service, "lock_listing_workflow", guarded)
    assert admin_action(api, report_id, action, {}).status_code == 401
    assert admin_action(api, report_id, action, auth(3)).status_code == 403
    guarded.assert_not_called()

    permission = "reports.manage" if action == "assign" else "reports.resolve"

    def revoke_after_guard(db, *args, **kwargs):
        guard(db, *args, **kwargs)
        db.execute(delete(AdminPermissionGrant).where(AdminPermissionGrant.permission == permission))

    monkeypatch.setattr(report_service, "lock_listing_workflow", revoke_after_guard)
    assert admin_action(api, report_id, action, auth(2)).status_code == 403
    with Session(inventory_engine) as db:
        assert db.get(Report, report_id).status == initial
        assert db.scalar(select(ReportHistory)) is None


def test_assignment_audit_failure_rolls_back_report_and_history(api, inventory_engine, monkeypatch):
    report_id, _ = seed_report(api, inventory_engine)
    audit = Mock(side_effect=SQLAlchemyError("synthetic audit failure"))
    monkeypatch.setattr(report_service, "record_security_audit", audit)
    with Session(inventory_engine) as db:
        with pytest.raises(SQLAlchemyError, match="synthetic audit failure"):
            ReportService(db).assign_to_self(report_id, 2, revalidate_admin=Mock())
        assert not db.in_transaction()
        assert db.get(Report, report_id).status == "open"
        assert db.scalar(select(ReportHistory)) is None
    audit.assert_called_once()


def test_dedicated_dispute_resolution_can_follow_general_closure(api, inventory_engine):
    report_id, lead_id = seed_report(api, inventory_engine, status="under_review")
    assert admin_action(api, report_id, "resolve", auth(2)).status_code == 200

    with Session(inventory_engine) as db:
        assert db.get(Lead, lead_id).dispute_status == "open"
        LeadService(db).resolve_dispute(lead_id, 2, "RENTED", "Confirmed rental record.")
        assert db.get(Lead, lead_id).dispute_status == "resolved"
        assert db.get(Report, report_id).status == "resolved"
        assert len(db.scalars(select(ReportHistory).where(ReportHistory.report_id == report_id)).all()) == 1
