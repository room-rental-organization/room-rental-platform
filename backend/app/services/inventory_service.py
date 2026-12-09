from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal, get_args, overload
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import sqlite3
from uuid import UUID

from sqlalchemy import Select, and_, exists, func, insert, or_, select, true, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import get_settings
from app.models.amenity import Amenity
from app.models.area import Area
from app.models.inventory import Property, PropertyCoverPhoto, RentableSpace
from app.models.listing import Listing
from app.repositories.area_repository import AreaRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.inventory_state import (
    ARCHIVE_BLOCKERS,
    SPACE_BLOCKER_CODES,
    inventory_state,
    inventory_summary,
    portfolio_listing_reconciliation,
    property_space_counts,
    room_rental_state,
)
from app.schemas.inventory import (
    ActiveRoomVacancy,
    ArchiveBlocker,
    BulkRoomIssue,
    BulkRoomRegistration,
    BulkRoomRegistrationResponse,
    InventorySummary,
    InventoryPortfolioSummary,
    SpaceArchiveEligibility,
    ListingLinkRequest,
    MembershipConfirmation,
    PropertyCreate,
    PropertyPage,
    PropertyPageWithSpaceCounts,
    PropertySpaceCounts,
    PropertyWithSpaceCounts,
    PropertyResponse,
    PropertyRoomDefaultsUpdate,
    PropertyUpdate,
    RentableSpaceCreate,
    RentableSpaceDeclaration,
    RentableSpacePage,
    RentableSpaceReadResponse,
    RentableSpaceResponse,
    RoomAdvertisementDefaults,
    RoomRentalState,
    RoomReconciliationReason,
    RentableSpaceUpdate,
)
from app.services.inventory_workflow_guard import begin_sqlite_inventory_write
from app.services.listing_service import ListingService
from app.services.security_audit_service import record_security_audit


PROPERTY_REGISTRATION_COLUMNS = ("properties.location", "properties.facility_ids")


class PropertyRegistrationMetadataUnavailable(Exception):
    pass


class InventoryNotFoundError(Exception):
    pass


class InventoryConflictError(Exception):
    pass


class InventoryBulkRegistrationError(Exception):
    def __init__(
        self,
        code: Literal["invalid_bulk_registration", "bulk_registration_conflict"],
        issues: list[BulkRoomIssue],
    ) -> None:
        self.code = code
        self.issues = issues
        super().__init__(code)


def _archive_blockers(codes: list[str]) -> list[ArchiveBlocker]:
    return [ArchiveBlocker(code=code, message=ARCHIVE_BLOCKERS[code]) for code in codes]


class InventoryLifecycleConflict(InventoryConflictError):
    def __init__(self, *codes: str) -> None:
        self.blockers = _archive_blockers(list(codes))
        super().__init__("Inventory lifecycle transition is blocked.")


class InventoryLifecycleUnavailableError(Exception):
    pass


class InventoryStaleVersionError(Exception):
    pass


class InventoryAreaError(Exception):
    pass


class InventoryAmenityError(Exception):
    pass


def _request_digest(values: dict[str, object]) -> bytes:
    return sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).digest()


def _space_creation_digest(property_id: int, room: RentableSpaceDeclaration) -> bytes:
    # Match the original single-room digest, including its affirmative confirmation.
    values = {"property_id": property_id, "name": room.name, "space_key": room.space_key, "confirmed": True}
    if room.advertisement_defaults is not None:
        values["advertisement_defaults"] = room.advertisement_defaults.model_dump(mode="json")
    return _request_digest(values)


def _new_manual_space(
    landlord_id: int, property_id: int, room: RentableSpaceDeclaration, digest: bytes, confirmed_at: datetime,
) -> RentableSpace:
    return RentableSpace(
        landlord_id=landlord_id,
        property_id=property_id,
        name=room.name,
        space_key=room.space_key,
        origin="manual",
        publication_policy="confirmed_opening",
        advertisement_defaults=(room.advertisement_defaults.model_dump(mode="json")
                                if room.advertisement_defaults is not None else None),
        membership_confirmed_at=confirmed_at,
        membership_confirmed_by_user_id=landlord_id,
        client_request_id=room.client_request_id,
        create_request_hash=digest,
    )


def _duplicate_indices(values: list[str] | list[UUID]) -> list[int]:
    seen = set()
    duplicate = set()
    for value in values:
        if value in seen:
            duplicate.add(value)
        seen.add(value)
    return [index for index, value in enumerate(values) if value in duplicate]


def _is_unique_conflict(error: IntegrityError) -> bool:
    original = error.orig
    return (
        getattr(original, "sqlstate", None) == "23505"
        or getattr(original, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"
    )


def _is_space_creation_conflict(error: IntegrityError) -> bool:
    original = error.orig
    return (
        getattr(getattr(original, "diag", None), "constraint_name", None) in {
            "rentable_spaces_create_request_key", "rentable_spaces_property_space_key_idx",
        }
        or (
            getattr(original, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"
            and str(original) in {
                "UNIQUE constraint failed: rentable_spaces.landlord_id, rentable_spaces.client_request_id",
                "UNIQUE constraint failed: rentable_spaces.property_id, rentable_spaces.space_key",
            }
        )
    )


def is_listing_space_conflict(error: IntegrityError) -> bool:
    original = error.orig
    return (
        getattr(getattr(original, "diag", None), "constraint_name", None)
        == "listings_rentable_space_key"
        or (
            getattr(original, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE"
            and str(original) == "UNIQUE constraint failed: listings.rentable_space_id"
        )
    )


def _ensure_replay_matches(existing_digest: bytes | None, digest: bytes) -> None:
    if existing_digest != digest:
        raise InventoryConflictError("Client request ID was already used with different input.")


def _require_current_version(entity: Property | RentableSpace, expected_version: int) -> None:
    if entity.row_version != expected_version:
        raise InventoryStaleVersionError


def _require_active(entity: Property | RentableSpace) -> None:
    if entity.archived_at is not None:
        raise InventoryConflictError("Archived inventory cannot be changed or used as a target.")


class InventoryService:
    """Owner-scoped inventory operations for an authenticated landlord ID."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._areas = AreaRepository(db)

    def create_property(
        self, landlord_id: int, changes: PropertyCreate,
    ) -> tuple[PropertyResponse, bool]:
        values = changes.model_dump(mode="json", exclude={"client_request_id"})
        for field in ("location", "facility_ids"):
            if values[field] is None:
                del values[field]
        if changes.facility_ids is not None:
            values["facility_ids"] = sorted(set(changes.facility_ids))
        digest = _request_digest(values)
        try:
            return self._create_property(landlord_id, changes, values, digest)
        except DBAPIError as exc:
            if not self._missing_optional_column(exc, PROPERTY_REGISTRATION_COLUMNS):
                raise
            return self._create_property(landlord_id, changes, values, digest, include_metadata=False)

    def _create_property(
        self, landlord_id: int, changes: PropertyCreate, values: dict, digest: bytes,
        *, include_metadata: bool = True,
    ) -> tuple[PropertyResponse, bool]:
        projection = self._property_read_query(landlord_id)
        if include_metadata:
            projection = projection.add_columns(Property.location, Property.facility_ids)
        lookup = projection.add_columns(Property.create_request_hash).where(
            Property.client_request_id == changes.client_request_id,
        )
        try:
            with self._write():
                existing = self._property_for_request(lookup)
                if existing is not None:
                    _ensure_replay_matches(existing["create_request_hash"], digest)
                    return PropertyResponse.model_validate(existing), False
                self._require_area(changes.area_id)
                if include_metadata:
                    self._require_amenities(changes.facility_ids or [])
                else:
                    location = changes.location
                    manual_address_only = location is None or (
                        location.source == "manual"
                        and location.model_dump(exclude_none=True) == {"source": "manual"}
                    )
                    if changes.facility_ids is not None or not manual_address_only:
                        raise PropertyRegistrationMetadataUnavailable
                    # The core record already contains the typed address. Keep the original request
                    # digest so retrying it after the additive migration preserves its identity.
                    values = {field: value for field, value in values.items() if field not in {"location", "facility_ids"}}
                statement = insert(Property.__table__).values(
                    landlord_id=landlord_id, client_request_id=changes.client_request_id,
                    create_request_hash=digest, **values,
                ).returning(*projection.selected_columns)
                return PropertyResponse.model_validate(self._db.execute(statement).mappings().one()), True
        except IntegrityError as exc:
            if not _is_unique_conflict(exc):
                raise
            existing = self._property_for_request(lookup)
            if existing is None:
                raise InventoryConflictError("Property creation conflicts with existing inventory.") from None
            _ensure_replay_matches(existing["create_request_hash"], digest)
            return PropertyResponse.model_validate(existing), False

    def _property_for_request(self, lookup: Select) -> RowMapping | None:
        return self._db.execute(lookup).mappings().one_or_none()

    def get_property_cover(self, landlord_id: int, property_id: int) -> PropertyCoverPhoto:
        photo = self._db.scalar(select(PropertyCoverPhoto).where(
            PropertyCoverPhoto.landlord_id == landlord_id, PropertyCoverPhoto.property_id == property_id,
        ))
        if photo is None:
            raise InventoryNotFoundError
        return photo

    def save_property_cover(self, landlord_id: int, property_id: int, content_type: str, content: bytes) -> None:
        with self._write():
            _require_active(self._owned_property(landlord_id, property_id, lock=True))
            photo = self._db.get(PropertyCoverPhoto, property_id)
            if photo is None:
                photo = PropertyCoverPhoto(property_id=property_id, landlord_id=landlord_id)
                self._db.add(photo)
            photo.content_type = content_type
            photo.content = content
            record_security_audit(self._db, actor_user_id=landlord_id, actor_role="landlord",
                                  action_type="inventory.property_cover_saved", resource_type="property",
                                  resource_id=property_id)

    def delete_property_cover(self, landlord_id: int, property_id: int) -> None:
        with self._write():
            _require_active(self._owned_property(landlord_id, property_id, lock=True))
            photo = self._db.get(PropertyCoverPhoto, property_id)
            if photo is not None:
                self._db.delete(photo)
                record_security_audit(self._db, actor_user_id=landlord_id, actor_role="landlord",
                                      action_type="inventory.property_cover_removed", resource_type="property",
                                      resource_id=property_id)

    def update_property_room_defaults(
        self, landlord_id: int, property_id: int, changes: PropertyRoomDefaultsUpdate,
    ) -> list[RentableSpaceResponse]:
        targets = {room.rentable_space_id: room.row_version for room in changes.rooms}
        patch = changes.defaults.model_dump(mode="json", exclude_unset=True)
        with self._write():
            _require_active(self._owned_property(landlord_id, property_id, lock=True))
            rows = self._db.execute(
                self._space_query(landlord_id).where(
                    RentableSpace.property_id == property_id, RentableSpace.rentable_space_id.in_(targets),
                ).order_by(RentableSpace.rentable_space_id).with_for_update(of=RentableSpace)
                .execution_options(populate_existing=True),
            ).all()
            if len(rows) != len(targets):
                raise InventoryNotFoundError
            self._require_amenities(changes.defaults.amenity_ids or [])
            for space, _ in rows:
                _require_active(space)
                _require_current_version(space, targets[space.rentable_space_id])
                defaults = RoomAdvertisementDefaults.model_validate({**(space.advertisement_defaults or {}), **patch})
                space.advertisement_defaults = defaults.model_dump(mode="json")
                space.row_version += 1
            self._db.flush()
            return [self._space_response(space, listing_id) for space, listing_id in rows]

    def get_property(self, landlord_id: int, property_id: int) -> PropertyResponse:
        rows = self._read_properties(self._property_read_query(landlord_id).where(Property.property_id == property_id))
        if not rows:
            raise InventoryNotFoundError
        return PropertyResponse.model_validate(rows[0])

    @staticmethod
    def _property_read_query(landlord_id: int):
        return select(
            Property.property_id, Property.name, Property.area_id, Property.private_address,
            Property.archived_at, Property.created_at, Property.updated_at, Property.row_version,
        ).where(Property.landlord_id == landlord_id)

    def _read_properties(self, query):
        return self._read_registration_projection(
            query.add_columns(Property.location, Property.facility_ids), lambda: query,
            PROPERTY_REGISTRATION_COLUMNS,
        ).all()

    def _read_registration_projection(
        self, query: Select, legacy_query: Callable[[], Select], optional_columns: tuple[str, ...],
    ):
        try:
            return self._db.execute(query).mappings()
        except DBAPIError as exc:
            if not self._missing_optional_column(exc, optional_columns):
                raise
            # These owner reads do not write. Clear PostgreSQL's aborted transaction before retrying
            # the same owner-scoped projection without the optional B1 columns.
            self._db.rollback()
            return self._db.execute(legacy_query()).mappings()

    @staticmethod
    def _missing_optional_column(exc: DBAPIError, optional_columns: tuple[str, ...]) -> bool:
        error = exc.orig
        if getattr(error, "sqlstate", None) == "42703":
            message = getattr(getattr(error, "diag", None), "message_primary", "")
            return message in {f"column {column} does not exist" for column in optional_columns}
        return isinstance(error, sqlite3.OperationalError) and str(error) in {
            f"no such column: {column}" for column in optional_columns
        }

    def _require_owned_property_id(self, landlord_id: int, property_id: int) -> None:
        if self._db.scalar(select(Property.property_id).where(
            Property.landlord_id == landlord_id, Property.property_id == property_id,
        )) is None:
            raise InventoryNotFoundError

    def list_properties(
        self,
        landlord_id: int,
        *,
        cursor: int | None = None,
        limit: int = 50,
        archived: bool | None = None,
        space_counts: bool = False,
        search: str | None = None,
    ) -> PropertyPage:
        limit = self._page_limit(limit)
        query = self._property_read_query(landlord_id)
        if cursor is not None:
            query = query.where(Property.property_id > cursor)
        if archived is not None:
            query = query.where(Property.archived_at.is_not(None) if archived else Property.archived_at.is_(None))
        if search and (term := search.strip().lower()):
            locality_match = select(Area.area_id).where(
                Area.area_id == Property.area_id,
                func.lower(Area.name).contains(term, autoescape=True),
            ).exists()
            query = query.where(or_(func.lower(Property.name).contains(term, autoescape=True), locality_match))
        rows = self._read_properties(query.order_by(Property.property_id).limit(limit + 1))
        items = [PropertyResponse.model_validate(row) for row in rows[:limit]]
        next_cursor = items[-1].property_id if len(rows) > limit else None
        if not space_counts:
            return PropertyPage(items=items, next_cursor=next_cursor)
        if not items:
            return PropertyPageWithSpaceCounts(items=[], next_cursor=None)

        counts = {
            row["property_id"]: PropertySpaceCounts.model_validate(row)
            for row in self._db.execute(
                property_space_counts(landlord_id, [item.property_id for item in items], date.today()),
            ).mappings()
        }
        empty = PropertySpaceCounts(
            active_managed_spaces=0, spaces_with_open_vacancies=0, spaces_with_current_occupancies=0,
            spaces_without_recorded_rental_status=0,
        )
        return PropertyPageWithSpaceCounts(
            items=[
                PropertyWithSpaceCounts(**item.model_dump(), space_counts=counts.get(item.property_id, empty))
                for item in items
            ],
            next_cursor=next_cursor,
        )

    def update_property(
        self, landlord_id: int, property_id: int, expected_version: int, changes: PropertyUpdate,
    ) -> PropertyResponse:
        with self._write():
            item = self._owned_property(landlord_id, property_id, lock=True)
            _require_current_version(item, expected_version)
            _require_active(item)
            values = changes.model_dump(mode="json", exclude_unset=True)
            if "facility_ids" in values and changes.facility_ids is not None:
                self._require_amenities(changes.facility_ids)
                values["facility_ids"] = sorted(set(changes.facility_ids))
            if "private_address" in values and values["private_address"] != item.private_address and "location" not in values:
                values["location"] = None
            if "area_id" in values:
                self._require_area(changes.area_id)
            for field, value in values.items():
                setattr(item, field, value)
            # Even an identical PATCH uses a versioned write.
            item.row_version += 1
            self._db.flush()
            return PropertyResponse.model_validate(item)

    def create_space(
        self, landlord_id: int, property_id: int, changes: RentableSpaceCreate,
    ) -> tuple[RentableSpaceResponse, bool]:
        digest = _space_creation_digest(property_id, changes)
        key = changes.client_request_id
        try:
            with self._write():
                parent = self._owned_property(landlord_id, property_id, lock=True)
                existing = self._space_for_request(landlord_id, key)
                if existing is not None:
                    return self._space_replay(existing, digest), False
                _require_active(parent)
                if changes.advertisement_defaults is not None:
                    self._require_amenities(changes.advertisement_defaults.amenity_ids or [])
                space = _new_manual_space(landlord_id, property_id, changes, digest, datetime.now(timezone.utc))
                self._db.add(space)
                self._db.flush()
                return self._space_response(space, None), True
        except IntegrityError as exc:
            if not _is_unique_conflict(exc):
                raise
            # The losing transaction released its lock and can now read a winner.
            self._owned_property(landlord_id, property_id)
            existing = self._space_for_request(landlord_id, key)
            if existing is not None:
                return self._space_replay(existing, digest), False
            raise InventoryConflictError("That space key is already used in this property.") from None

    def create_spaces_bulk(
        self, landlord_id: int, property_id: int, changes: BulkRoomRegistration,
    ) -> BulkRoomRegistrationResponse:
        rooms = changes.rooms
        issues = []
        duplicate_keys = _duplicate_indices([room.space_key for room in rooms])
        if duplicate_keys:
            issues.append(BulkRoomIssue(
                code="duplicate_space_key", item_indices=duplicate_keys,
                message="Declare a distinct physical key for each room.",
            ))
        duplicate_requests = _duplicate_indices([room.client_request_id for room in rooms])
        if duplicate_requests:
            issues.append(BulkRoomIssue(
                code="duplicate_client_request_id", item_indices=duplicate_requests,
                message="Use a distinct client request ID for each declaration.",
            ))
        if issues:
            raise InventoryBulkRegistrationError("invalid_bulk_registration", issues)

        digests = [_space_creation_digest(property_id, room) for room in rooms]
        try:
            with self._write():
                replay = self._bulk_replay_or_validate(landlord_id, property_id, rooms, digests)
                if replay is not None:
                    return replay

                self._require_amenities({
                    amenity_id for room in rooms if room.advertisement_defaults is not None
                    for amenity_id in room.advertisement_defaults.amenity_ids or []
                })
                now = datetime.now(timezone.utc)
                spaces = [
                    _new_manual_space(landlord_id, property_id, room, digest, now)
                    for room, digest in zip(rooms, digests, strict=True)
                ]
                # Cross-property batches share an owner UUID index. Acquire claims in
                # the same UUID order even when the callers supply a different order.
                self._db.add_all(sorted(spaces, key=lambda space: space.client_request_id))
                self._db.flush()
                for space in spaces:
                    record_security_audit(
                        self._db, actor_user_id=landlord_id, actor_role="landlord",
                        action_type="inventory.space_created", resource_type="rentable_space",
                        resource_id=space.rentable_space_id,
                    )
                return BulkRoomRegistrationResponse(
                    property_id=property_id, requested_count=len(spaces),
                    created_count=len(spaces), replayed_count=0,
                    rooms=[self._space_response(space, None) for space in spaces],
                )
        except IntegrityError as exc:
            if not _is_space_creation_conflict(exc):
                raise
            # The failed transaction released its lock. Classify any committed
            # winner using fresh owner-scoped reads without another insert attempt.
            with self._write():
                replay = self._bulk_replay_or_validate(landlord_id, property_id, rooms, digests)
                if replay is not None:
                    return replay
                raise InventoryBulkRegistrationError("bulk_registration_conflict", [BulkRoomIssue(
                    code="registration_conflict", item_indices=list(range(len(rooms))),
                    message="Registration conflicted with another change. Refresh and review the batch.",
                )]) from None

    def _bulk_replay_or_validate(
        self, landlord_id: int, property_id: int,
        rooms: list[RentableSpaceDeclaration], digests: list[bytes],
    ) -> BulkRoomRegistrationResponse | None:
        parent = self._owned_property(landlord_id, property_id, lock=True)
        _require_active(parent)
        by_request = {
            space.client_request_id: (space, listing_id)
            for space, listing_id in self._db.execute(self._space_query(landlord_id).where(
                RentableSpace.client_request_id.in_([room.client_request_id for room in rooms]),
            ).execution_options(populate_existing=True))
        }
        replayed = []
        conflicting = []
        for index, (room, digest) in enumerate(zip(rooms, digests, strict=True)):
            match = by_request.get(room.client_request_id)
            if match is None:
                continue
            if match[0].property_id != property_id or match[0].create_request_hash != digest:
                conflicting.append(index)
            else:
                replayed.append(index)
        if conflicting:
            raise InventoryBulkRegistrationError("bulk_registration_conflict", [BulkRoomIssue(
                code="client_request_id_conflict", item_indices=conflicting,
                message="These client request IDs were already used with different input.",
            )])
        if len(replayed) == len(rooms):
            return BulkRoomRegistrationResponse(
                property_id=property_id, requested_count=len(rooms),
                created_count=0, replayed_count=len(rooms),
                rooms=[self._space_response(*by_request[room.client_request_id]) for room in rooms],
            )
        if replayed:
            raise InventoryBulkRegistrationError("bulk_registration_conflict", [BulkRoomIssue(
                code="mixed_replay", item_indices=replayed,
                message="These entries were already registered. Submit new declarations as a separate batch.",
            )])

        reserved_keys = set(self._db.scalars(select(RentableSpace.space_key).where(
            RentableSpace.landlord_id == landlord_id,
            RentableSpace.property_id == property_id,
            RentableSpace.space_key.in_([room.space_key for room in rooms]),
        )))
        conflicts = [index for index, room in enumerate(rooms) if room.space_key in reserved_keys]
        if conflicts:
            raise InventoryBulkRegistrationError("bulk_registration_conflict", [BulkRoomIssue(
                code="space_key_conflict", item_indices=conflicts,
                message="These physical keys are already registered under this property.",
            )])
        return None

    def get_space(self, landlord_id: int, space_id: int) -> RentableSpaceReadResponse:
        today = date.today()
        row = self._read_registration_projection(
            room_rental_state(landlord_id, today, space_id=space_id),
            lambda: room_rental_state(landlord_id, today, space_id=space_id, include_registration_metadata=False),
            ("rentable_spaces.advertisement_defaults",),
        ).one_or_none()
        if row is None:
            raise InventoryNotFoundError
        return self._read_space_response(row, today)

    def list_spaces(
        self,
        landlord_id: int,
        *,
        cursor: int | None = None,
        limit: int = 50,
        archived: bool | None = None,
        property_id: int | None = None,
        provisional: bool | None = None,
        as_of_date: date | None = None,
        management_now: datetime | None = None,
    ) -> RentableSpacePage:
        limit = self._page_limit(limit)
        query = select(RentableSpace.rentable_space_id.label("space_id")).where(
            RentableSpace.landlord_id == landlord_id,
        )
        if property_id is not None:
            self._require_owned_property_id(landlord_id, property_id)
            query = query.where(RentableSpace.property_id == property_id)
        if cursor is not None:
            query = query.where(RentableSpace.rentable_space_id > cursor)
        if archived is not None:
            query = query.where(
                RentableSpace.archived_at.is_not(None) if archived else RentableSpace.archived_at.is_(None),
            )
        if provisional is not None:
            query = query.where(
                RentableSpace.property_id.is_(None) if provisional else RentableSpace.property_id.is_not(None),
            )
        # The lookahead projects only an ID. Rental-state expressions run for the page itself.
        window = query.order_by(RentableSpace.rentable_space_id).limit(limit + 1).cte("owned_room_window")
        visible = select(window.c.space_id).order_by(window.c.space_id).limit(limit)
        has_more = select(func.count()).select_from(window).scalar_subquery() > limit
        today = as_of_date or date.today()
        rows = self._read_registration_projection(
            room_rental_state(landlord_id, today, room_ids=visible).add_columns(has_more.label("has_more")),
            lambda: room_rental_state(
                landlord_id, today, room_ids=visible, include_registration_metadata=False,
            ).add_columns(has_more.label("has_more")),
            ("rentable_spaces.advertisement_defaults",),
        ).all()
        items = [self._read_space_response(row, today) for row in rows]
        if management_now is not None:
            self._set_group_management_status(landlord_id, items, management_now)
        return RentableSpacePage(
            items=items,
            next_cursor=rows[-1]["space_id"] if rows and rows[-1]["has_more"] else None,
        )

    def _set_group_management_status(
        self, landlord_id: int, rooms: list[RentableSpaceReadResponse], now: datetime,
    ) -> None:
        ids = [room.listing_id for room in rooms if room.listing_id is not None and room.archived_at is None]
        advertised = set()
        if ids:
            published = ListingRepository(self._db).public_statement(tuple(ListingService.PUBLISHED_DECISIONS), now)
            advertised = set(self._db.scalars(published.with_only_columns(Listing.listing_id).where(
                Listing.landlord_id == landlord_id, Listing.listing_id.in_(ids),
            )))
        for room in rooms:
            state = room.rental_state
            vacancy = state.active_vacancy
            expires = vacancy.expires_at if vacancy else None
            if expires is not None and expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            active = room.archived_at is None
            state.publicly_advertised = active and room.listing_id in advertised
            state.confirmed_vacant = (
                active and state.current_occupancy is False and not state.reconciliation_required
                and vacancy is not None and vacancy.status == "open" and vacancy.availability_date <= state.as_of_date
                and (expires is None or expires > now)
            )

    def update_space(
        self, landlord_id: int, space_id: int, expected_version: int, changes: RentableSpaceUpdate,
    ) -> RentableSpaceResponse:
        with self._write():
            space, listing_id = self._owned_space(landlord_id, space_id)
            property_id = space.property_id
            if property_id is not None:
                _require_active(self._owned_property(landlord_id, property_id, lock=True))
            space, listing_id = self._owned_space(landlord_id, space_id, lock=True)
            if space.property_id != property_id:
                raise InventoryStaleVersionError
            _require_current_version(space, expected_version)
            _require_active(space)
            if "advertisement_defaults" in changes.model_fields_set:
                if property_id is None:
                    raise InventoryConflictError("Confirm the room's property before saving advertisement defaults.")
                defaults = changes.advertisement_defaults
                if defaults is not None:
                    self._require_amenities(defaults.amenity_ids or [])
                space.advertisement_defaults = defaults.model_dump(mode="json") if defaults is not None else None
            if changes.name is not None:
                space.name = changes.name
            space.row_version += 1
            self._db.flush()
            return self._space_response(space, listing_id)

    def confirm_membership(
        self, landlord_id: int, space_id: int, expected_version: int, changes: MembershipConfirmation,
    ) -> RentableSpaceResponse:
        try:
            with self._write():
                parent = self._owned_property(landlord_id, changes.property_id, lock=True)
                space, listing_id = self._owned_space(landlord_id, space_id, lock=True)
                _require_current_version(space, expected_version)
                _require_active(parent)
                _require_active(space)
                if space.property_id is not None:
                    raise InventoryConflictError("This space already has confirmed membership.")
                space.property_id = parent.property_id
                space.space_key = changes.space_key
                space.membership_confirmed_at = datetime.now(timezone.utc)
                space.membership_confirmed_by_user_id = landlord_id
                record_security_audit(
                    self._db,
                    actor_user_id=landlord_id,
                    actor_role="landlord",
                    action_type="inventory.membership_confirmed",
                    resource_type="rentable_space",
                    resource_id=space.rentable_space_id,
                )
                self._db.flush()
                return self._space_response(space, listing_id)
        except IntegrityError as exc:
            if not _is_unique_conflict(exc):
                raise
            raise InventoryConflictError("That space key is already used in this property.") from None

    def lock_unlinked_space_for_listing(
        self, landlord_id: int, space_id: int, *, expected_version: int | None = None,
    ) -> RentableSpace:
        """Lock an eligible space in property-first order within the caller's transaction."""
        begin_sqlite_inventory_write(self._db)
        target = self._db.execute(
            select(RentableSpace.property_id, RentableSpace.row_version).where(
                RentableSpace.landlord_id == landlord_id,
                RentableSpace.rentable_space_id == space_id,
            ),
        ).one_or_none()
        if target is None:
            raise InventoryNotFoundError
        property_id, observed_version = target
        if property_id is None:
            if expected_version is not None and observed_version != expected_version:
                raise InventoryStaleVersionError
            raise InventoryConflictError("Confirm the rentable space before linking a listing.")

        parent = self._owned_property(landlord_id, property_id, lock=True)
        space, _ = self._owned_space(landlord_id, space_id, lock=True)
        if expected_version is not None:
            _require_current_version(space, expected_version)
        _require_active(parent)
        _require_active(space)
        if space.property_id != parent.property_id:
            raise InventoryConflictError("Rentable space membership changed. Refresh and retry.")

        # A separate statement sees links committed while this transaction
        # waited for the space row lock.
        claim = self._db.scalar(
            select(Listing.listing_id).where(Listing.rentable_space_id == space_id),
        )
        if claim is not None:
            raise InventoryConflictError("This rentable space already has a canonical listing.")
        return space

    def record_listing_link(self, space: RentableSpace) -> None:
        """Advance a locked space version and record its new link without committing."""
        space.row_version += 1
        record_security_audit(
            self._db,
            actor_user_id=space.landlord_id,
            actor_role="landlord",
            action_type="inventory.listing_linked",
            resource_type="rentable_space",
            resource_id=space.rentable_space_id,
        )

    def link_listing(
        self, landlord_id: int, space_id: int, expected_version: int, changes: ListingLinkRequest,
    ) -> RentableSpaceResponse:
        try:
            with self._write():
                space = self.lock_unlinked_space_for_listing(
                    landlord_id, space_id, expected_version=expected_version,
                )
                owned_listing = (
                    Listing.listing_id == changes.listing_id,
                    Listing.landlord_id == landlord_id,
                )
                # The conditional write locks only the listing. Leave its
                # metadata timestamp and all workflow fields unchanged.
                linked_id = self._db.scalar(
                    update(Listing)
                    .where(*owned_listing, Listing.rentable_space_id.is_(None))
                    .values(rentable_space_id=space_id, updated_at=Listing.updated_at)
                    .returning(Listing.listing_id),
                )
                if linked_id is None:
                    if self._db.scalar(select(Listing.listing_id).where(*owned_listing)) is None:
                        raise InventoryNotFoundError
                    raise InventoryConflictError("This listing already has a canonical rentable space.")
                self.record_listing_link(space)
                self._db.flush()
                return self._space_response(space, linked_id)
        except IntegrityError as exc:
            if not is_listing_space_conflict(exc):
                raise
            raise InventoryConflictError("This rentable space already has a canonical listing.") from None

    def space_archive_eligibility(self, landlord_id: int, space_id: int) -> SpaceArchiveEligibility:
        space, _ = self._owned_space(landlord_id, space_id)
        codes = (
            ["already_archived"] if space.archived_at is not None
            else self._space_blocker_codes(landlord_id, space_id)
        )
        return SpaceArchiveEligibility(eligible=not codes, blockers=_archive_blockers(codes))

    @overload
    def summarize(self, landlord_id: int, property_id: None = None) -> InventoryPortfolioSummary: ...

    @overload
    def summarize(self, landlord_id: int, property_id: int) -> InventorySummary: ...

    def summarize(self, landlord_id: int, property_id: int | None = None) -> InventorySummary:
        counts = select(
            func.count().filter(Property.archived_at.is_(None)).label("active_properties"),
            func.count().filter(Property.archived_at.is_not(None)).label("archived_properties"),
        ).where(Property.landlord_id == landlord_id)
        if property_id is not None:
            self._require_owned_property_id(landlord_id, property_id)
            counts = counts.where(Property.property_id == property_id)
        properties = counts.subquery()
        spaces = inventory_summary(
            inventory_state(landlord_id, date.today(), property_id=property_id),
        ).subquery()
        statement = select(*properties.c, *spaces.c).select_from(properties.join(spaces, true()))
        if property_id is not None:
            row = self._db.execute(statement).mappings().one()
            return InventorySummary(property_id=property_id, **row)

        listings = portfolio_listing_reconciliation(landlord_id).subquery()
        row = self._db.execute(statement.add_columns(*listings.c).join(listings, true())).mappings().one()
        return InventoryPortfolioSummary(
            **row,
            reconciliation_incomplete=any(
                row[key] > 0 for key in (
                    "spaces_requiring_reconciliation", "unmapped_legacy_listings", "invalid_listing_links",
                )
            ),
        )

    def transition_property(
        self, landlord_id: int, property_id: int, expected_version: int, *, archive: bool,
    ) -> PropertyResponse:
        with self._write():
            self._require_lifecycle_enabled()
            item = self._owned_property(landlord_id, property_id, lock=True)
            self._require_transition(item, expected_version, archive=archive)
            if archive:
                summary = self.summarize(landlord_id, property_id)
                foreign_child = self._db.scalar(select(exists().where(
                    RentableSpace.property_id == property_id, RentableSpace.landlord_id != landlord_id,
                )))
                codes = []
                if summary.active_managed_spaces:
                    codes.append("active_child_spaces")
                if summary.spaces_requiring_reconciliation or foreign_child:
                    codes.append("property_integrity_issue")
                if codes:
                    raise InventoryLifecycleConflict(*codes)
            self._record_transition(item, "property", property_id, archive=archive)
            self._db.flush()
            return PropertyResponse.model_validate(item)

    def transition_space(
        self, landlord_id: int, space_id: int, expected_version: int, *, archive: bool,
    ) -> RentableSpaceResponse:
        with self._write():
            self._require_lifecycle_enabled()
            observed, _ = self._owned_space(landlord_id, space_id)
            property_id = observed.property_id
            parent = None
            if property_id is not None:
                try:
                    parent = self._owned_property(landlord_id, property_id, lock=True)
                except InventoryNotFoundError:
                    raise InventoryLifecycleConflict("reconciliation_required") from None
            space, listing_id = self._owned_space(landlord_id, space_id, lock=True)
            self._require_transition(space, expected_version, archive=archive)
            if space.property_id != property_id:
                raise InventoryStaleVersionError
            if archive:
                codes = self._space_blocker_codes(landlord_id, space_id)
                if codes:
                    raise InventoryLifecycleConflict(*codes)
            elif parent is None:
                raise InventoryLifecycleConflict("reconciliation_required")
            elif parent.archived_at is not None:
                raise InventoryLifecycleConflict("archived_parent")
            self._record_transition(space, "rentable_space", space_id, archive=archive)
            self._db.flush()
            return self._space_response(space, listing_id)

    def _space_blocker_codes(self, landlord_id: int, space_id: int) -> list[str]:
        row = self._db.execute(
            inventory_state(landlord_id, date.today(), space_id=space_id),
        ).mappings().one()
        return [code for code in SPACE_BLOCKER_CODES if row[code]]

    def _require_lifecycle_enabled(self) -> None:
        if not get_settings().inventory_lifecycle_enabled:
            raise InventoryLifecycleUnavailableError
        connection = self._db.connection()
        dialect = connection.dialect.name
        if dialect == "sqlite":
            return
        if dialect != "postgresql" or connection.get_isolation_level() != "READ COMMITTED":
            raise InventoryLifecycleUnavailableError

    @staticmethod
    def _require_transition(
        item: Property | RentableSpace, expected_version: int, *, archive: bool,
    ) -> None:
        _require_current_version(item, expected_version)
        if archive and item.archived_at is not None:
            raise InventoryLifecycleConflict("already_archived")
        if not archive and item.archived_at is None:
            raise InventoryLifecycleConflict("already_active")

    def _record_transition(
        self, item: Property | RentableSpace, resource_type: str, resource_id: int, *, archive: bool,
    ) -> None:
        item.archived_at = datetime.now(timezone.utc) if archive else None
        item.archived_by_user_id = item.landlord_id if archive else None
        record_security_audit(
            self._db,
            actor_user_id=item.landlord_id,
            actor_role="landlord",
            action_type="inventory.archived" if archive else "inventory.restored",
            resource_type=resource_type,
            resource_id=resource_id,
        )

    def _owned_property(self, landlord_id: int, property_id: int, *, lock: bool = False) -> Property:
        query = select(Property).where(
            Property.landlord_id == landlord_id, Property.property_id == property_id,
        )
        if lock:
            query = query.with_for_update(of=Property)
        item = self._db.scalar(query.execution_options(populate_existing=True))
        if item is None:
            raise InventoryNotFoundError
        return item

    def _owned_space(
        self, landlord_id: int, space_id: int, *, lock: bool = False,
    ) -> tuple[RentableSpace, int | None]:
        query = self._space_query(landlord_id).where(RentableSpace.rentable_space_id == space_id)
        if lock:
            query = query.with_for_update(of=RentableSpace)
        row = self._db.execute(query.execution_options(populate_existing=True)).one_or_none()
        if row is None:
            raise InventoryNotFoundError
        space, listing_id = row
        return space, listing_id

    @staticmethod
    def _space_query(landlord_id: int):
        return select(RentableSpace, Listing.listing_id).outerjoin(
            Listing,
            and_(
                Listing.rentable_space_id == RentableSpace.rentable_space_id,
                Listing.landlord_id == RentableSpace.landlord_id,
            ),
        ).where(RentableSpace.landlord_id == landlord_id)

    @staticmethod
    def _space_response(space: RentableSpace, listing_id: int | None) -> RentableSpaceResponse:
        return RentableSpaceResponse.model_validate(space).model_copy(update={"listing_id": listing_id})

    @staticmethod
    def _read_space_response(row: RowMapping, today: date) -> RentableSpaceReadResponse:
        reasons = [code for code in get_args(RoomReconciliationReason) if row[code]]
        occupancy_known = row["listing_id"] is not None and not (
            row["filled_vacancy_missing_occupancy"] or row["legacy_occupancy_unconfirmed"]
        )
        vacancy = None
        if row["vacancy_id"] is not None:
            vacancy = ActiveRoomVacancy(
                vacancy_id=row["vacancy_id"], status=row["vacancy_status"],
                availability_date=row["availability_date"], expires_at=row["expires_at"],
            )
        state = RoomRentalState(
            as_of_date=today,
            listing_status=row["listing_status"],
            listing_room_type=row["listing_room_type"],
            listing_monthly_rent=row["listing_monthly_rent"],
            active_vacancy=vacancy,
            current_occupancy=True if row["ongoing_occupancy"] else False if occupancy_known else None,
            future_occupancy=True if row["future_occupancy"] else False if occupancy_known else None,
            reconciliation_required=bool(reasons),
            reconciliation_reasons=reasons,
        )
        return RentableSpaceReadResponse.model_validate({
            **row, "rentable_space_id": row["space_id"], "rental_state": state,
        })

    def _space_replay(self, existing: RentableSpace, digest: bytes) -> RentableSpaceResponse:
        _ensure_replay_matches(existing.create_request_hash, digest)
        return self._space_response(*self._owned_space(existing.landlord_id, existing.rentable_space_id))

    def _space_for_request(self, landlord_id: int, key: UUID) -> RentableSpace | None:
        return self._db.scalar(select(RentableSpace).where(
            RentableSpace.landlord_id == landlord_id, RentableSpace.client_request_id == key,
        ).execution_options(populate_existing=True))

    def _require_amenities(self, amenity_ids: list[int] | set[int]) -> None:
        if amenity_ids and set(self._db.scalars(select(Amenity.amenity_id).where(
            Amenity.amenity_id.in_(amenity_ids),
        ))) != set(amenity_ids):
            raise InventoryAmenityError

    def _require_area(self, area_id: int | None) -> None:
        if area_id is not None and self._areas.get_by_id(area_id) is None:
            raise InventoryAreaError

    @staticmethod
    def _page_limit(limit: int) -> int:
        if not 1 <= limit <= 100:
            raise ValueError("Inventory page limit must be between 1 and 100.")
        return limit

    @contextmanager
    def _write(self) -> Iterator[None]:
        try:
            begin_sqlite_inventory_write(self._db)
            yield
            self._db.commit()
        except StaleDataError:
            self._db.rollback()
            raise InventoryStaleVersionError from None
        except Exception:
            self._db.rollback()
            raise
