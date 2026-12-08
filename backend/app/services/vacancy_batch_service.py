from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, lazyload

from app.models.inventory import RentableSpace
from app.models.listing import Listing
from app.models.vacancy import Vacancy
from app.models.vacancy_creation_batch import VacancyCreationBatchReceipt
from app.repositories.vacancy_preparation import read_preparation
from app.repositories.vacancy_repository import ACTIVE_STATUSES
from app.schemas.vacancy import VacancyCreateRequest
from app.schemas.vacancy_batch import (
    BulkVacancyRequest, BulkVacancyResponse, VacancyBatchIssue, VacancyMapping, VacancyMappings, VacancyPreparation,
)
from app.services.inventory_service import InventoryNotFoundError
from app.services.inventory_workflow_guard import begin_sqlite_inventory_write
from app.services.listing_draft_batch_service import batch_property_query, batch_room_lock_query
from app.services.rental_state_token import BUSINESS_ZONE, RentalStateSigner, snapshot_bytes
from app.services.vacancy_service import VacancyService, VacancyValidationError

_DIGEST_VERSION = 1
_MAPPINGS = TypeAdapter(VacancyMappings)


class VacancyBatchError(Exception):
    def __init__(self, code: str, issues: list[VacancyBatchIssue] | None = None):
        self.code = code
        self.issues = issues or []


def _issue(code: str, indices: list[int], field: str | None = None) -> VacancyBatchIssue:
    return VacancyBatchIssue(code=code, item_indices=indices, field=field)


def _terms(request: BulkVacancyRequest) -> list[VacancyCreateRequest]:
    issues = []
    for field in ("rentable_space_id", "listing_id"):
        ids = [getattr(target, field) for target in request.targets]
        counts = Counter(ids)
        duplicates = [i for i, identifier in enumerate(ids) if counts[identifier] > 1]
        if duplicates:
            issues.append(_issue("duplicate_target", duplicates, field))
    if issues:
        raise VacancyBatchError("invalid_vacancy_batch", issues)
    default = request.defaults.model_dump()
    return [
        VacancyCreateRequest.model_validate({**default, **target.overrides.model_dump(exclude_unset=True)})
        for target in request.targets
    ]


def _request_digest(property_id, targets, terms):
    return sha256(snapshot_bytes([
        _DIGEST_VERSION, property_id,
        [[target.rentable_space_id, target.listing_id, target.expected_room_version,
          target.expected_rental_state, change.availability_date.isoformat(), format(change.monthly_rent, ".2f")]
         for target, change in zip(targets, terms, strict=True)],
    ])).digest()


def _unique_conflict(exc: IntegrityError, name: str, sqlite_columns: str) -> bool:
    original = exc.orig
    return (
        getattr(getattr(original, "diag", None), "constraint_name", None) == name
        or (getattr(original, "sqlite_errorname", None) in {
            "SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_UNIQUE",
        } and str(original) == f"UNIQUE constraint failed: {sqlite_columns}")
    )


def batch_listing_lock_query(owner_id: int, room_ids: list[int], listing_ids: list[int]):
    return (
        select(Listing).options(lazyload("*"))
        .where(Listing.landlord_id == owner_id, Listing.listing_id.in_(listing_ids),
               Listing.rentable_space_id.in_(room_ids))
        .order_by(Listing.listing_id).with_for_update(of=Listing)
        .execution_options(populate_existing=True)
    )


def _response(property_id, request_id, mappings, *, replayed):
    count = len(mappings)
    return BulkVacancyResponse(
        property_id=property_id, client_request_id=request_id, requested_count=count,
        outcome="replayed" if replayed else "created",
        created_count=0 if replayed else count, replayed_count=count if replayed else 0,
        vacancies=mappings,
    )


class VacancyBatchService:
    def __init__(self, db: Session) -> None:
        self._db = db

    def preview(self, owner_id: int, room_ids: list[int], *, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        today = now.astimezone(BUSINESS_ZONE).date()
        signer = RentalStateSigner() if room_ids else None
        return {
            room_id: VacancyPreparation(
                rentable_space_id=room_id, listing_id=facts.state["listing_id"],
                room_version=facts.state["row_version"], as_of_date=today,
                eligible=not facts.reasons, reasons=facts.reasons, publication_gate=facts.publication_gate,
                active_vacancy=facts.active_vacancy, current_occupancy=facts.current_occupancy,
                future_occupancy=facts.future_occupancy, earliest_availability_date=facts.earliest,
                legacy_visibility_impact=facts.legacy_visibility_impact,
                reviewed_rental_state=signer.issue(facts.snapshot, now),
            )
            for room_id, facts in read_preparation(self._db, owner_id, room_ids, today).items()
        }

    def create(
        self, owner_id: int, property_id: int, request: BulkVacancyRequest, *, now: datetime | None = None,
    ) -> BulkVacancyResponse:
        terms = _terms(request)
        targets = request.targets
        digest = _request_digest(property_id, targets, terms)
        room_ids = [target.rentable_space_id for target in targets]
        listing_ids = [target.listing_id for target in targets]
        request_id = request.client_request_id
        try:
            begin_sqlite_inventory_write(self._db, required=True)
            prior = self._replay(owner_id, property_id, request_id, digest, room_ids, listing_ids)
            if prior is not None:
                self._db.commit()
                return prior
            parent = self._db.execute(batch_property_query(owner_id, property_id)).one_or_none()
            if parent is None:
                raise InventoryNotFoundError
            # A waiter on the property lock must see any receipt committed while it waited.
            prior = self._replay(owner_id, property_id, request_id, digest, room_ids, listing_ids)
            if prior is not None:
                self._db.commit()
                return prior

            listings = self._lock_targets(owner_id, property_id, room_ids, listing_ids)
            now = now or datetime.now(timezone.utc)
            today = now.astimezone(BUSINESS_ZONE).date()
            # Observe one clock value after all required locks.
            facts = read_preparation(self._db, owner_id, room_ids, today)
            self._validate(targets, terms, facts, now, today)
            vacancy_service = VacancyService(self._db)
            mappings = []
            for target, change in zip(targets, terms, strict=True):
                vacancy = vacancy_service._stage_upcoming(
                    listings[target.listing_id], owner_id, change, caller_owns_rollback=True,
                    actor_role="landlord",
                )
                mappings.append(VacancyMapping(
                    rentable_space_id=target.rentable_space_id, listing_id=target.listing_id,
                    vacancy_id=vacancy.vacancy_id, initial_status="upcoming",
                ))
            result = _response(property_id, request_id, mappings, replayed=False)
            self._db.add(VacancyCreationBatchReceipt(
                landlord_id=owner_id, property_id=property_id, client_request_id=request_id,
                digest_version=_DIGEST_VERSION, request_digest=digest,
                result=[mapping.model_dump() for mapping in mappings],
            ))
            self._db.commit()
            return result
        except IntegrityError as exc:
            self._db.rollback()
            try:
                if _unique_conflict(
                    exc, "vacancy_creation_batch_receipts_pkey",
                    "vacancy_creation_batch_receipts.landlord_id, vacancy_creation_batch_receipts.client_request_id",
                ):
                    prior = self._replay(owner_id, property_id, request_id, digest, room_ids, listing_ids)
                    if prior is not None:
                        return prior
                elif _unique_conflict(exc, "vacancies_one_active_per_listing_idx", "vacancies.listing_id"):
                    active = set(self._db.scalars(
                        select(Vacancy.listing_id).join(Listing)
                        .where(Listing.landlord_id == owner_id, Vacancy.listing_id.in_(listing_ids),
                               Vacancy.status.in_(ACTIVE_STATUSES)),
                    ))
                    raise VacancyBatchError("vacancy_batch_conflict", [
                        _issue("active_vacancy_exists", [i for i, listing_id in enumerate(listing_ids) if listing_id in active]),
                    ]) from None
            finally:
                self._db.rollback()
            raise
        except Exception:
            self._db.rollback()
            raise

    def _lock_targets(self, owner_id, property_id, room_ids, listing_ids):
        owned_rooms = dict(self._db.execute(
            select(RentableSpace.rentable_space_id, RentableSpace.property_id)
            .where(RentableSpace.landlord_id == owner_id, RentableSpace.rentable_space_id.in_(room_ids)),
        ).all())
        # Detect foreign or missing selections before returning any per-item feedback.
        owned_listings = dict(self._db.execute(
            select(Listing.listing_id, Listing.rentable_space_id)
            .where(Listing.landlord_id == owner_id, Listing.listing_id.in_(listing_ids)),
        ).all())
        if len(owned_rooms) != len(room_ids) or len(owned_listings) != len(listing_ids):
            raise InventoryNotFoundError

        issues = []
        for i, (room_id, listing_id) in enumerate(zip(room_ids, listing_ids, strict=True)):
            parent_id = owned_rooms[room_id]
            if parent_id is None:
                issues.append(_issue("provisional_room", [i]))
            elif parent_id != property_id or owned_listings[listing_id] != room_id:
                issues.append(_issue("incorrect_canonical_association", [i]))
        if issues:
            raise VacancyBatchError("vacancy_batch_conflict", issues)

        rooms = list(self._db.scalars(batch_room_lock_query(owner_id, property_id, room_ids)))
        if len(rooms) != len(room_ids):
            raise VacancyBatchError("vacancy_batch_conflict", [_issue("stale_rental_state", [])])
        listings = {listing.listing_id: listing for listing in self._db.scalars(
            batch_listing_lock_query(owner_id, room_ids, listing_ids),
        )}
        issues = [
            _issue("incorrect_canonical_association", [i])
            for i, (room_id, listing_id) in enumerate(zip(room_ids, listing_ids, strict=True))
            if listing_id not in listings or listings[listing_id].rentable_space_id != room_id
        ]
        if issues:
            raise VacancyBatchError("vacancy_batch_conflict", issues)
        return listings

    @staticmethod
    def _validate(targets, terms, facts, now, today):
        signer = RentalStateSigner()
        conflicts = []
        invalid = []
        for i, (target, change) in enumerate(zip(targets, terms, strict=True)):
            state = facts.get(target.rentable_space_id)
            if state is None or state.state["listing_id"] != target.listing_id:
                conflicts.append(_issue("incorrect_canonical_association", [i]))
                continue
            if state.state["row_version"] != target.expected_room_version:
                conflicts.append(_issue("stale_room_version", [i]))
            token_issue = signer.conflict(target.expected_rental_state, state.snapshot, now)
            if token_issue:
                conflicts.append(_issue(token_issue, [i]))
            conflicts.extend(_issue(reason, [i]) for reason in state.reasons)
            try:
                VacancyService._validate_availability_date(change.availability_date, today)
            except VacancyValidationError:
                invalid.append(_issue("invalid_availability_date", [i], "availability_date"))
            else:
                if state.earliest and change.availability_date < state.earliest:
                    conflicts.append(_issue("occupancy_overlap", [i], "availability_date"))
        if conflicts:
            raise VacancyBatchError("vacancy_batch_conflict", conflicts)
        if invalid:
            raise VacancyBatchError("invalid_vacancy_batch", invalid)

    def _replay(
        self, owner_id: int, property_id: int, request_id: UUID, digest: bytes, room_ids: list[int],
        listing_ids: list[int],
    ):
        receipt = self._db.get(VacancyCreationBatchReceipt, (owner_id, request_id), populate_existing=True)
        if receipt is None:
            return None
        if receipt.property_id != property_id or receipt.digest_version != _DIGEST_VERSION or receipt.request_digest != digest:
            raise VacancyBatchError("request_identity_conflict")
        try:
            mappings = _MAPPINGS.validate_python(receipt.result)
        except ValidationError:
            raise SQLAlchemyError("Invalid stored vacancy batch receipt.") from None
        if (
            [mapping.rentable_space_id for mapping in mappings] != room_ids
            or [mapping.listing_id for mapping in mappings] != listing_ids
            or len({mapping.vacancy_id for mapping in mappings}) != len(room_ids)
        ):
            raise SQLAlchemyError("Invalid stored vacancy batch receipt.")
        return _response(property_id, request_id, mappings, replayed=True)
