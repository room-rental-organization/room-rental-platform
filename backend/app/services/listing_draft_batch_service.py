from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing
from app.models.listing_draft_batch import ListingDraftBatchReceipt
from app.schemas.landlord_listing import ListingCreateRequest
from app.schemas.listing_draft_batch import (
    BulkListingDraftRequest, BulkListingDraftResponse, DraftBatchIssue,
    DraftCreationRecord, DraftMapping, DraftReceiptResult,
)
from app.services.inventory_service import InventoryNotFoundError, is_listing_space_conflict
from app.services.inventory_workflow_guard import begin_sqlite_inventory_write
from app.services.landlord_listing_service import (
    LandlordListingService, ListingAmenityNotFoundError, ListingAreaNotFoundError,
)


_DIGEST_VERSION = 1
_RECEIPT_RESULT = TypeAdapter(DraftReceiptResult)
_CENTS = Decimal("0.01")


class ListingDraftBatchError(Exception):
    def __init__(self, code: str, issues: list[DraftBatchIssue] | None = None):
        self.code = code
        self.issues = issues or []


def _issue(code: str, positions: list[int], field: str | None = None) -> DraftBatchIssue:
    return DraftBatchIssue(code=code, item_indices=positions, field=field)


def _effective_drafts(request: BulkListingDraftRequest) -> list[ListingCreateRequest]:
    counts = Counter(target.rentable_space_id for target in request.targets)
    duplicates = [i for i, target in enumerate(request.targets) if counts[target.rentable_space_id] > 1]
    if duplicates:
        raise ListingDraftBatchError("invalid_draft_batch", [_issue("duplicate_target", duplicates, "rentable_space_id")])

    defaults = request.defaults.model_dump(exclude_unset=True)
    issues = []
    result = []
    for position, target in enumerate(request.targets):
        merged = {**defaults, **target.details.model_dump(exclude_unset=True)}
        try:
            draft = ListingCreateRequest.model_validate(merged)
        except ValidationError as exc:
            for error in exc.errors():
                loc = error["loc"]
                field = loc[0] if loc and loc[0] in ListingCreateRequest.model_fields else None
                issues.append(_issue("invalid_listing_field", [position], field))
            continue
        # PostgreSQL text cannot store NUL or invalid Unicode scalar values.
        for field in ("title", "description", "address", "google_place_id"):
            value = getattr(draft, field)
            if value is not None and ("\x00" in value or any("\ud800" <= char <= "\udfff" for char in value)):
                issues.append(_issue("invalid_listing_field", [position], field))
        result.append(draft.model_copy(update={"amenities": sorted(set(draft.amenities))}))
    if issues:
        raise ListingDraftBatchError("invalid_draft_batch", issues)
    return result


def _draft_digest(property_id: int, request: BulkListingDraftRequest, drafts: list[ListingCreateRequest]) -> bytes:
    targets = []
    for target, draft in zip(request.targets, drafts, strict=True):
        fields = draft.model_dump(mode="json")
        for field in ("monthly_rent", "deposit_amount"):
            amount = getattr(draft, field)
            fields[field] = format((amount or Decimal(0)).quantize(_CENTS), "f")
        for field in ("latitude", "longitude"):
            if fields[field] == 0:
                fields[field] = 0.0
        targets.append([target.rentable_space_id, target.expected_room_version, fields])
    snapshot = json.dumps(
        [_DIGEST_VERSION, property_id, targets], sort_keys=True, separators=(",", ":"), allow_nan=False,
    )
    return sha256(snapshot.encode("utf-8")).digest()


def _receipt_collision(error: IntegrityError) -> bool:
    original = error.orig
    return (
        getattr(getattr(original, "diag", None), "constraint_name", None)
        == "listing_draft_batch_receipts_pkey"
        or (
            getattr(original, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_PRIMARYKEY"
            and str(original) == "UNIQUE constraint failed: listing_draft_batch_receipts.landlord_id, "
            "listing_draft_batch_receipts.client_request_id"
        )
    )


def batch_property_query(landlord_id: int, property_id: int):
    return (
        select(Property.archived_at).where(Property.landlord_id == landlord_id, Property.property_id == property_id)
        .with_for_update(of=Property)
    )


def batch_room_lock_query(landlord_id: int, property_id: int, ids: list[int]):
    return (
        select(RentableSpace)
        .where(
            RentableSpace.landlord_id == landlord_id, RentableSpace.property_id == property_id,
            RentableSpace.rentable_space_id.in_(ids),
        )
        .order_by(RentableSpace.rentable_space_id)
        .with_for_update(of=RentableSpace)
        .execution_options(populate_existing=True)
    )


def _canonical_claims(db: Session, landlord_id: int, ids: list[int]) -> set[int]:
    return set(db.scalars(select(Listing.rentable_space_id).where(
        Listing.landlord_id == landlord_id, Listing.rentable_space_id.in_(ids),
    )))


def _response(
    property_id: int, request_id: UUID, mappings: list[DraftMapping], *, replayed: bool,
) -> BulkListingDraftResponse:
    count = len(mappings)
    return BulkListingDraftResponse(
        property_id=property_id, client_request_id=request_id, requested_count=count,
        outcome="replayed" if replayed else "created",
        created_count=0 if replayed else count, replayed_count=count if replayed else 0,
        drafts=[DraftCreationRecord(**entry.model_dump()) for entry in mappings],
    )


class ListingDraftBatchService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._listing_service = LandlordListingService(db)

    def create(
        self, landlord_id: int, property_id: int, request: BulkListingDraftRequest,
    ) -> BulkListingDraftResponse:
        drafts = _effective_drafts(request)
        digest = _draft_digest(property_id, request, drafts)
        ids = [target.rentable_space_id for target in request.targets]
        positions = {room_id: index for index, room_id in enumerate(ids)}
        try:
            begin_sqlite_inventory_write(self._db)
            parent = self._db.execute(batch_property_query(landlord_id, property_id)).one_or_none()
            if parent is None:
                raise InventoryNotFoundError
            prior = self._replay(landlord_id, property_id, request.client_request_id, digest, ids)
            if prior is not None:
                self._db.commit()
                return prior

            rooms = self._lock_eligible_rooms(landlord_id, property_id, request, ids, parent.archived_at is not None)
            mapping_by_room = {}
            for room in rooms:
                position = positions[room.rentable_space_id]
                listing_id = self._stage_room(room, drafts[position], position)
                mapping_by_room[room.rentable_space_id] = DraftMapping(
                    rentable_space_id=room.rentable_space_id, listing_id=listing_id,
                )
            mappings = [mapping_by_room[room_id] for room_id in ids]
            result = _response(property_id, request.client_request_id, mappings, replayed=False)
            self._db.add(ListingDraftBatchReceipt(
                landlord_id=landlord_id, client_request_id=request.client_request_id, property_id=property_id,
                request_digest=digest, digest_version=_DIGEST_VERSION,
                result=[entry.model_dump() for entry in mappings],
            ))
            self._db.commit()
            return result
        except IntegrityError as exc:
            self._db.rollback()
            if _receipt_collision(exc):
                # Different properties have different parent locks. After the losing
                # transaction rolls back, only a committed owner receipt can replay.
                try:
                    prior = self._replay(landlord_id, property_id, request.client_request_id, digest, ids)
                    if prior is not None:
                        return prior
                finally:
                    self._db.rollback()
            elif is_listing_space_conflict(exc):
                try:
                    claims = _canonical_claims(self._db, landlord_id, ids)
                    indices = [index for index, room_id in enumerate(ids) if room_id in claims]
                    raise ListingDraftBatchError("draft_batch_conflict", [
                        _issue("canonical_listing_exists" if indices else "registration_conflict", indices),
                    ]) from None
                finally:
                    self._db.rollback()
            raise
        except StaleDataError:
            self._db.rollback()
            raise ListingDraftBatchError("draft_batch_conflict", [_issue("stale_room_version", [])]) from None
        except Exception:
            self._db.rollback()
            raise

    def _lock_eligible_rooms(
        self, landlord_id: int, property_id: int, request: BulkListingDraftRequest, ids: list[int], archived: bool,
    ) -> list[RentableSpace]:
        owned = dict(self._db.execute(
            select(RentableSpace.rentable_space_id, RentableSpace.property_id)
            .where(RentableSpace.landlord_id == landlord_id, RentableSpace.rentable_space_id.in_(ids)),
        ).all())
        if len(owned) != len(ids):
            raise InventoryNotFoundError
        if archived:
            raise ListingDraftBatchError("draft_batch_conflict", [_issue("archived_property", [])])

        # Never lock a room under a different property while holding this parent.
        issues = []
        for position, room_id in enumerate(ids):
            if owned[room_id] is None:
                issues.append(_issue("provisional_room", [position]))
            elif owned[room_id] != property_id:
                issues.append(_issue("wrong_property", [position]))
        if issues:
            raise ListingDraftBatchError("draft_batch_conflict", issues)

        rooms = list(self._db.scalars(batch_room_lock_query(landlord_id, property_id, ids)))
        by_id = {room.rentable_space_id: room for room in rooms}
        if len(by_id) != len(ids):
            raise ListingDraftBatchError("draft_batch_conflict", [_issue("room_membership_changed", [])])

        # Separate statement after all room locks so READ COMMITTED sees a winning claim.
        claims = _canonical_claims(self._db, landlord_id, ids)
        for position, target in enumerate(request.targets):
            room = by_id[target.rentable_space_id]
            if room.archived_at is not None:
                issues.append(_issue("archived_room", [position]))
            elif room.rentable_space_id in claims:
                issues.append(_issue("canonical_listing_exists", [position]))
            elif room.row_version != target.expected_room_version:
                issues.append(_issue("stale_room_version", [position], "expected_room_version"))
        if issues:
            raise ListingDraftBatchError("draft_batch_conflict", issues)
        return rooms

    def _stage_room(self, room: RentableSpace, draft: ListingCreateRequest, position: int) -> int:
        try:
            return self._listing_service.stage_locked_room_draft(room, draft)
        except ListingAreaNotFoundError:
            raise ListingDraftBatchError("invalid_draft_batch", [_issue("invalid_area_id", [position], "area_id")]) from None
        except ListingAmenityNotFoundError:
            raise ListingDraftBatchError("invalid_draft_batch", [_issue("invalid_amenities", [position], "amenities")]) from None

    def _replay(
        self, landlord_id: int, property_id: int, request_id: UUID, digest: bytes, ids: list[int],
    ) -> BulkListingDraftResponse | None:
        receipt = self._db.get(ListingDraftBatchReceipt, (landlord_id, request_id), populate_existing=True)
        if receipt is None:
            return None
        if (
            receipt.property_id != property_id or receipt.digest_version != _DIGEST_VERSION
            or receipt.request_digest != digest
        ):
            raise ListingDraftBatchError("request_identity_conflict")
        try:
            mappings = _RECEIPT_RESULT.validate_python(receipt.result)
        except ValidationError:
            raise SQLAlchemyError("Invalid stored draft receipt.") from None
        if [item.rentable_space_id for item in mappings] != ids or len({item.listing_id for item in mappings}) != len(ids):
            raise SQLAlchemyError("Invalid stored draft receipt.")
        return _response(property_id, request_id, mappings, replayed=True)

