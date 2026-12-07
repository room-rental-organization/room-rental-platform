"""Owner-scoped inventory state derived from existing rental records."""
from datetime import date

from sqlalchemy import and_, func, or_, select

from app.models.contact_request import ContactRequest
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead
from app.models.listing import Listing
from app.models.report import Report
from app.models.vacancy import Occupancy, Vacancy
from app.repositories.vacancy_repository import ACTIVE_STATUSES


ARCHIVE_BLOCKERS = {
    "active_listing": "Close or withdraw the active listing before archiving.",
    "pending_listing": "Resolve or withdraw the pending listing before archiving.",
    "upcoming_vacancy": "Resolve the upcoming vacancy before archiving.",
    "open_vacancy": "Resolve the open vacancy before archiving.",
    "paused_vacancy": "Resolve the paused vacancy before archiving.",
    "ongoing_occupancy": "Resolve the ongoing occupancy before archiving.",
    "future_occupancy": "Resolve the future occupancy before archiving.",
    "unresolved_enquiry": "Resolve pending or approved enquiries before archiving.",
    "unresolved_lead": "Resolve open leads before archiving.",
    "unresolved_dispute": "Resolve open rental disputes before archiving.",
    "reconciliation_required": "Review provisional or inconsistent legacy inventory before archiving.",
    "active_child_spaces": "Archive all child spaces explicitly before archiving the property.",
    "property_integrity_issue": "Review inconsistent child inventory before archiving the property.",
    "archived_parent": "Restore the parent property first.",
    "already_archived": "This inventory is already archived.",
    "already_active": "This inventory is already active.",
}


def _vacancy_in(status: str):
    return select(Vacancy.vacancy_id).where(
        Vacancy.listing_id == Listing.listing_id, Vacancy.status == status,
    ).exists()


def inventory_state(
    landlord_id: int, today: date, *, property_id: int | None = None,
    space_id: int | None = None, room_ids=None, include_room_data: bool = False,
):
    occupancy = select(Occupancy.occupancy_id).where(
        Occupancy.listing_id == Listing.listing_id,
        or_(Occupancy.move_out_date.is_(None), Occupancy.move_out_date > today),
    )
    missing_occupancy = select(Vacancy.vacancy_id).where(
        Vacancy.listing_id == Listing.listing_id,
        Vacancy.status == "filled",
        ~select(Occupancy.occupancy_id).where(
            Occupancy.vacancy_id == Vacancy.vacancy_id,
            Occupancy.listing_id == Vacancy.listing_id,
        ).exists(),
    ).correlate(Listing).exists()
    open_leads = select(Lead.lead_id).where(Lead.listing_id == Listing.listing_id)
    enquiry = select(ContactRequest.request_id).where(
        ContactRequest.listing_id == Listing.listing_id,
        ContactRequest.status.in_(("pending", "approved")),
    ).exists()
    dispute_report = select(Report.report_id).join(Lead, Lead.lead_id == Report.lead_id).where(
        Lead.listing_id == Listing.listing_id, Report.status.in_(("open", "under_review")),
    ).exists()
    foreign_listing = select(Listing.listing_id).where(
        Listing.rentable_space_id == RentableSpace.rentable_space_id,
        Listing.landlord_id != RentableSpace.landlord_id,
    ).correlate(RentableSpace).exists()
    reasons = {
        "provisional_membership": RentableSpace.property_id.is_(None),
        "property_unavailable": and_(RentableSpace.property_id.is_not(None), Property.property_id.is_(None)),
        "active_room_under_archived_property": and_(Property.archived_at.is_not(None), RentableSpace.archived_at.is_(None)),
        "legacy_listing_missing": and_(
            RentableSpace.origin == "legacy_listing", Listing.listing_id.is_(None), ~foreign_listing,
        ),
        "listing_ownership_mismatch": foreign_listing,
        "filled_vacancy_missing_occupancy": missing_occupancy,
        "legacy_occupancy_unconfirmed": and_(
            func.coalesce(or_(Listing.status == "taken", Listing.availability_status.in_(("reserved", "occupied"))), False),
            ~occupancy.exists(),
        ),
    }
    vacancy_flags = [
        (func.coalesce(Vacancy.status == status, False) if include_room_data else _vacancy_in(status))
        .label(f"{status}_vacancy")
        for status in ACTIVE_STATUSES
    ]
    query = select(
        RentableSpace.rentable_space_id.label("space_id"),
        RentableSpace.property_id,
        RentableSpace.archived_at,
        Listing.listing_id,
        func.coalesce(Listing.status == "active", False).label("active_listing"),
        func.coalesce(Listing.status == "pending", False).label("pending_listing"),
        *vacancy_flags,
        occupancy.where(Occupancy.move_in_date <= today).exists().label("ongoing_occupancy"),
        occupancy.where(Occupancy.move_in_date > today).exists().label("future_occupancy"),
        enquiry.label("unresolved_enquiry"),
        open_leads.where(~Lead.stage.in_(("RENTED", "UNSUCCESSFUL"))).exists().label("unresolved_lead"),
        or_(
            open_leads.where(Lead.dispute_status == "open").exists(),
            dispute_report,
        ).label("unresolved_dispute"),
        or_(*reasons.values()).label("reconciliation_required"),
    ).select_from(RentableSpace).outerjoin(
        Property,
        and_(Property.property_id == RentableSpace.property_id, Property.landlord_id == RentableSpace.landlord_id),
    ).outerjoin(
        Listing, and_(
            Listing.rentable_space_id == RentableSpace.rentable_space_id,
            Listing.landlord_id == RentableSpace.landlord_id,
        ),
    ).where(RentableSpace.landlord_id == landlord_id)
    if include_room_data:
        # The partial unique index guarantees at most one active vacancy for each listing.
        query = query.outerjoin(
            Vacancy, and_(Vacancy.listing_id == Listing.listing_id, Vacancy.status.in_(ACTIVE_STATUSES)),
        ).add_columns(
            RentableSpace.name, RentableSpace.kind, RentableSpace.space_key,
            RentableSpace.created_at, RentableSpace.updated_at, RentableSpace.row_version,
            Listing.status.label("listing_status"),
            Vacancy.vacancy_id, Vacancy.status.label("vacancy_status"),
            Vacancy.availability_date, Vacancy.expires_at,
            *(condition.label(code) for code, condition in reasons.items()),
        )
    if room_ids is not None:
        query = query.where(RentableSpace.rentable_space_id.in_(room_ids))
    if property_id is not None:
        query = query.where(RentableSpace.property_id == property_id)
    if space_id is not None:
        query = query.where(RentableSpace.rentable_space_id == space_id)
    return query


SPACE_BLOCKER_CODES = (
    "active_listing", "pending_listing", "upcoming_vacancy", "open_vacancy",
    "paused_vacancy", "ongoing_occupancy", "future_occupancy",
    "unresolved_enquiry", "unresolved_lead", "unresolved_dispute",
    "reconciliation_required",
)


def _archived_workflow_drift(columns):
    return and_(columns.archived_at.is_not(None), or_(*(
        columns[code] for code in SPACE_BLOCKER_CODES if code != "reconciliation_required"
    )))


def room_rental_state(landlord_id: int, today: date, *, space_id: int | None = None, room_ids=None):
    facts = inventory_state(
        landlord_id, today, space_id=space_id, room_ids=room_ids, include_room_data=True,
    ).subquery()
    return select(
        *facts.c, _archived_workflow_drift(facts.c).label("archived_room_with_activity"),
    ).order_by(facts.c.space_id)


def inventory_summary(state):
    spaces = state.subquery()
    c = spaces.c
    return select(
        func.count().label("total_spaces"),
        func.count().filter(c.archived_at.is_(None)).label("active_managed_spaces"),
        func.count().filter(c.archived_at.is_not(None)).label("archived_spaces"),
        func.count().filter(c.property_id.is_(None)).label("provisional_spaces"),
        func.count().filter(c.listing_id.is_not(None)).label("linked_spaces"),
        func.count().filter(c.listing_id.is_(None)).label("unlinked_spaces"),
        func.count().filter(c.open_vacancy).label("spaces_with_open_vacancies"),
        func.count().filter(c.upcoming_vacancy).label("spaces_with_upcoming_vacancies"),
        func.count().filter(c.paused_vacancy).label("spaces_with_paused_vacancies"),
        func.count().filter(c.ongoing_occupancy).label("spaces_with_current_occupancies"),
        func.count().filter(~or_(c.open_vacancy, c.upcoming_vacancy, c.paused_vacancy)).label(
            "spaces_without_active_vacancy",
        ),
        func.count().filter(or_(
            c.reconciliation_required, _archived_workflow_drift(c),
        )).label("spaces_requiring_reconciliation"),
    ).select_from(spaces)
