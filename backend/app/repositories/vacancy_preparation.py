"""Page-scoped rental facts used for both preview and locked submission."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, func, select

from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.inventory import Property
from app.models.lead import Lead, LeadDisputeHistory, LeadStageHistory
from app.models.listing import Listing
from app.models.listing_moderation import ListingModeration
from app.models.report import Report, ReportHistory
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.repositories.inventory_state import room_rental_state
from app.schemas.vacancy_batch import PreparationVacancy


# Bound the returned interval evidence independently of the room-page size.
_MAX_INTERVALS = 256
_RECONCILIATION = (
    "provisional_membership", "property_unavailable", "active_room_under_archived_property",
    "legacy_listing_missing", "listing_ownership_mismatch", "filled_vacancy_missing_occupancy",
    "legacy_occupancy_unconfirmed", "archived_room_with_activity",
)
_WORKFLOW = ("unresolved_enquiry", "unresolved_lead", "unresolved_dispute")


@dataclass
class PreparationFacts:
    state: dict
    reasons: list[str]
    publication_gate: bool
    active_vacancy: PreparationVacancy | None
    current_occupancy: bool | None
    future_occupancy: bool | None
    earliest: date | None
    legacy_visibility_impact: bool
    snapshot: list


def _history_marker(history, workflow, foreign_key, workflow_id):
    return (
        select(func.max(history.history_id)).join(workflow, foreign_key == workflow_id)
        .where(workflow.listing_id == Listing.listing_id).correlate(Listing)
        .scalar_subquery()
    )


def preparation_query(owner_id: int, room_ids: list[int], today: date):
    state = room_rental_state(owner_id, today, room_ids=room_ids).subquery()
    latest_moderation = (
        select(ListingModeration.moderation_id)
        .where(ListingModeration.listing_id == Listing.listing_id)
        .order_by(ListingModeration.decided_at.desc(), ListingModeration.moderation_id.desc())
        .limit(1).correlate(Listing).scalar_subquery()
    )
    latest_vacancy = (
        select(func.max(Vacancy.vacancy_id)).where(Vacancy.listing_id == Listing.listing_id)
        .correlate(Listing).scalar_subquery()
    )
    vacancy_event = (
        select(func.max(VacancyLifecycleEvent.event_id)).join(Vacancy)
        .where(Vacancy.listing_id == Listing.listing_id).correlate(Listing).scalar_subquery()
    )
    report_history = (
        select(func.max(ReportHistory.history_id)).join(Report).join(Lead)
        .where(
            Lead.listing_id == Listing.listing_id,
            ReportHistory.action.in_(("submitted", "assigned", "resolved", "dismissed")),
        ).correlate(Listing).scalar_subquery()
    )
    return (
        select(
            *state.c, Property.archived_at.label("property_archived"),
            Listing.availability_status, Listing.updated_at.label("listing_updated"),
            ListingModeration.decision, ListingModeration.moderation_id,
            latest_vacancy.label("latest_vacancy"),
            vacancy_event.label("vacancy_event"),
            _history_marker(ContactRequestHistory, ContactRequest,
                            ContactRequestHistory.request_id, ContactRequest.request_id).label("enquiry_history"),
            _history_marker(LeadStageHistory, Lead,
                            LeadStageHistory.lead_id, Lead.lead_id).label("lead_history"),
            _history_marker(LeadDisputeHistory, Lead,
                            LeadDisputeHistory.lead_id, Lead.lead_id).label("dispute_history"),
            report_history.label("report_history"),
        )
        .select_from(state)
        .outerjoin(Property, and_(Property.property_id == state.c.property_id, Property.landlord_id == owner_id))
        .outerjoin(Listing, and_(Listing.listing_id == state.c.listing_id, Listing.landlord_id == owner_id))
        .outerjoin(ListingModeration, ListingModeration.moderation_id == latest_moderation)
    )


def _occupancy_rows(db, listing_ids: list[int]):
    if not listing_ids:
        return {}
    ranked = (
        select(
            Occupancy.listing_id, Occupancy.occupancy_id, Occupancy.vacancy_id,
            Occupancy.move_in_date, Occupancy.move_out_date, Occupancy.updated_at,
            Vacancy.status, Vacancy.availability_date,
            func.row_number().over(
                partition_by=Occupancy.listing_id,
                order_by=(Occupancy.move_in_date, Occupancy.occupancy_id),
            ).label("ordinal"),
        )
        .outerjoin(Vacancy, and_(
            Vacancy.vacancy_id == Occupancy.vacancy_id, Vacancy.listing_id == Occupancy.listing_id,
        ))
        .where(Occupancy.listing_id.in_(listing_ids))
        .subquery()
    )
    by_listing = defaultdict(list)
    for row in db.execute(
        select(ranked).where(ranked.c.ordinal <= _MAX_INTERVALS + 1)
        .order_by(ranked.c.listing_id, ranked.c.ordinal),
    ):
        by_listing[row.listing_id].append(row)
    return by_listing


def _occupancy_facts(intervals, today: date):
    current = []
    future = False
    overlap = False
    invalid = len(intervals) > _MAX_INTERVALS
    previous = None
    for row in intervals:
        start, end = row.move_in_date, row.move_out_date
        if row.status != "filled" or row.availability_date is None or start < row.availability_date:
            invalid = True
        if end is not None and end < start:
            invalid = True
        if start > today:
            future = True
        if end == start:
            continue  # Empty intervals occupy no calendar day.
        if previous is not None and (previous.move_out_date is None or previous.move_out_date > start):
            overlap = True
        previous = row
        if start <= today and (end is None or end > today):
            current.append(row)
    return current, future, overlap, invalid


def _evaluate(owner_id: int, row: dict, intervals, today: date) -> PreparationFacts:
    reasons = []
    if row["property_id"] is None:
        reasons.append("provisional_room")
    if row["property_archived"] is not None:
        reasons.append("archived_property")
    if row["archived_at"] is not None:
        reasons.append("archived_room")
    if row["listing_id"] is None:
        reasons.append("incorrect_canonical_association")

    publication_gate = row["listing_status"] == "active" and row["decision"] == "approved"
    if not publication_gate and row["listing_id"] is not None:
        reasons.append("moderation_restriction")
    visibility_impact = (
        row["listing_status"] == "active" and row["decision"] in {"approved", "restored"}
        and row["availability_status"] == "available" and row["latest_vacancy"] is None
    )
    if visibility_impact:
        reasons.append("legacy_visibility_impact")

    active = None
    if row["vacancy_id"] is not None:
        active = PreparationVacancy(
            vacancy_id=row["vacancy_id"], status=row["vacancy_status"],
            availability_date=row["availability_date"], expires_at=row["expires_at"],
        )
        reasons.append("active_vacancy_exists")
    if any(row[key] for key in _WORKFLOW):
        reasons.append("unresolved_rental_workflow")

    current, future, overlap, invalid = _occupancy_facts(intervals, today)
    recorded_turnover = any(interval.move_out_date == today for interval in intervals)
    unknown = (
        invalid or row["filled_vacancy_missing_occupancy"]
        or any(interval.move_out_date is None for interval in current)
        or (row["availability_status"] == "occupied" and not current and not recorded_turnover)
    )
    if (
        row["availability_status"] == "reserved"
        or (row["availability_status"] == "available" and current)
    ):
        reasons.append("contradictory_rental_state")
    if any(
        row[key] for key in _RECONCILIATION
        if key != "legacy_occupancy_unconfirmed"
    ):
        reasons.append("reconciliation_required")
    if row["legacy_occupancy_unconfirmed"] and not (
        recorded_turnover and row["availability_status"] == "occupied" and row["listing_status"] == "active"
    ):
        unknown = True
    if unknown:
        reasons.append("unknown_occupancy")
    if overlap:
        reasons.append("occupancy_overlap")
    if future:
        reasons.append("future_occupancy")
    earliest = None if unknown or overlap or future else (current[0].move_out_date if current else today)

    # Exclude display fields and the unneeded parts of the room state projection.
    excluded = {"name", "kind", "space_key", "created_at", "updated_at"}
    snapshot = [
        owner_id, today, {key: value for key, value in row.items() if key not in excluded},
        [list(interval) for interval in intervals], reasons, visibility_impact,
    ]
    known_intervals = bool(intervals) and len(intervals) <= _MAX_INTERVALS
    return PreparationFacts(
        row, reasons, publication_gate, active, bool(current) if known_intervals else None,
        future if known_intervals else None, earliest, visibility_impact, snapshot,
    )


def read_preparation(db, owner_id: int, room_ids: list[int], today: date):
    if not room_ids:
        return {}
    rows = db.execute(preparation_query(owner_id, room_ids, today)).mappings().all()
    occupancy = _occupancy_rows(db, [row["listing_id"] for row in rows if row["listing_id"] is not None])
    return {
        row["space_id"]: _evaluate(owner_id, dict(row), occupancy.get(row["listing_id"], ()), today)
        for row in rows
    }
