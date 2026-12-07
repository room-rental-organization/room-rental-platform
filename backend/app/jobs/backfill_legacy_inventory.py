"""Standalone backfill for explicitly marked synthetic SQLite inventory."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from sqlalchemy import and_, create_engine, event, func, insert, inspect, select, text
from sqlalchemy.engine import Connection, Engine, URL
from sqlalchemy.exc import SQLAlchemyError

from app.models.inventory import RentableSpace
from app.models.listing import Listing
from app.models.user import User


FIXTURE_PURPOSE = "c1-inventory-disposable-synthetic"

_listings = Listing.__table__
_spaces = RentableSpace.__table__
_users = User.__table__
_owner_exists = select(_users.c.user_id).where(
    _users.c.user_id == _listings.c.landlord_id,
).exists()

# Core .update() would include Listing.updated_at's onupdate default.
_LINK_LISTING = text(
    "UPDATE listings SET rentable_space_id = :space_id "
    "WHERE listing_id = :listing_id AND landlord_id = :landlord_id "
    "AND rentable_space_id IS NULL"
)


class BackfillError(RuntimeError):
    """An operational failure with a credential- and row-data-free message."""


@dataclass(frozen=True)
class Reconciliation:
    listing_count: int
    high_water_listing_id: int | None
    eligible_unmapped: int
    unmapped_without_owner: int
    mapped_provisional: int
    mapped_other: int
    missing_space_links: int
    cross_owner_links: int
    duplicate_space_links: int
    orphan_legacy_spaces: int

    @property
    def has_mapping_errors(self) -> bool:
        return any((
            self.missing_space_links,
            self.cross_owner_links,
            self.duplicate_space_links,
            self.orphan_legacy_spaces,
        ))


@dataclass(frozen=True)
class PassResult:
    high_water_listing_id: int | None
    committed_batches: int
    mapped_listings: int


@dataclass(frozen=True)
class BackfillReport:
    mode: str
    before: Reconciliation
    after: Reconciliation
    passes: tuple[PassResult, ...] = ()

    @property
    def complete(self) -> bool:
        return not (
            self.after.eligible_unmapped
            or self.after.unmapped_without_owner
            or self.after.has_mapping_errors
        )


def run_backfill(
    engine: Engine,
    *,
    execute: bool = False,
    batch_size: int = 100,
    max_batches_per_pass: int = 100,
    catch_up_passes: int = 1,
) -> BackfillReport:
    """Preview or map listings on a marked synthetic SQLite fixture.

    The write algorithm has a PostgreSQL lock strategy, but enabling PostgreSQL
    requires a separately approved target-verification entry point.
    """
    if not 1 <= batch_size <= 1000 or not 1 <= max_batches_per_pass <= 1000:
        raise ValueError("Batch size and maximum batches must be between 1 and 1000.")
    if not 0 <= catch_up_passes <= 10:
        raise ValueError("Catch-up passes must be between 0 and 10.")
    if engine.dialect.name != "sqlite":
        raise BackfillError("Only marked synthetic SQLite fixtures are enabled in C1.3b.")

    try:
        with engine.connect() as connection:
            _verify_fixture(connection)
            before = _reconcile(connection)

        if not execute:
            return BackfillReport("dry-run", before, before)
        if before.has_mapping_errors:
            raise BackfillError("Existing inventory inconsistencies must be reviewed in dry-run.")

        results = [
            _run_pass(
                engine, before.high_water_listing_id, batch_size, max_batches_per_pass,
            ),
        ]
        for _ in range(catch_up_passes):
            with engine.connect() as connection:
                high_water = connection.scalar(select(func.max(_listings.c.listing_id)))
            results.append(_run_pass(engine, high_water, batch_size, max_batches_per_pass))
        with engine.connect() as connection:
            after = _reconcile(connection)
    except SQLAlchemyError:
        raise BackfillError(
            "Database operation failed. Run a dry-run on the marked fixture before resuming."
        ) from None

    return BackfillReport("execute", before, after, tuple(results))


def _verify_fixture(connection: Connection) -> None:
    if not inspect(connection).has_table("inventory_backfill_fixture", schema="main"):
        raise BackfillError("Synthetic fixture marker missing or invalid.")
    purposes = connection.exec_driver_sql(
        "SELECT purpose FROM main.inventory_backfill_fixture LIMIT 2",
    ).scalars().all()
    if purposes != [FIXTURE_PURPOSE]:
        raise BackfillError("Synthetic fixture marker missing or invalid.")
    if any(
        row.name not in {"main", "temp"}
        for row in connection.exec_driver_sql("PRAGMA database_list")
    ):
        raise BackfillError("Attached SQLite databases are outside the fixture scope.")


def _reconcile(connection: Connection) -> Reconciliation:
    unlinked = _listings.c.rentable_space_id.is_(None)
    linked = _listings.c.rentable_space_id.is_not(None)
    found = _spaces.c.rentable_space_id.is_not(None)
    same_owner = _spaces.c.landlord_id == _listings.c.landlord_id
    provisional = and_(
        _spaces.c.origin == "legacy_listing",
        _spaces.c.property_id.is_(None),
    )
    duplicate_links = select(_listings.c.rentable_space_id).where(linked).group_by(
        _listings.c.rentable_space_id,
    ).having(func.count() > 1).subquery()
    orphan_spaces = select(func.count()).select_from(_spaces).where(
        _spaces.c.origin == "legacy_listing",
        ~select(_listings.c.listing_id).where(
            _listings.c.rentable_space_id == _spaces.c.rentable_space_id,
        ).exists(),
    )
    counts = select(
        func.count().label("listing_count"),
        func.max(_listings.c.listing_id).label("high_water_listing_id"),
        func.count().filter(unlinked, _owner_exists).label("eligible_unmapped"),
        func.count().filter(unlinked, ~_owner_exists).label("unmapped_without_owner"),
        func.count().filter(found, same_owner, provisional).label("mapped_provisional"),
        func.count().filter(found, same_owner, ~provisional).label("mapped_other"),
        func.count().filter(linked, ~found).label("missing_space_links"),
        func.count().filter(found, ~same_owner).label("cross_owner_links"),
        select(func.count()).select_from(duplicate_links).scalar_subquery().label(
            "duplicate_space_links",
        ),
        orphan_spaces.scalar_subquery().label("orphan_legacy_spaces"),
    ).select_from(_listings.outerjoin(
        _spaces, _listings.c.rentable_space_id == _spaces.c.rentable_space_id,
    ))
    return Reconciliation(**connection.execute(counts).mappings().one())


def _candidate_query(
    high_water: int,
    cursor: int | None,
    batch_size: int,
    *,
    dialect: str,
):
    candidates = select(_listings.c.listing_id, _listings.c.landlord_id, _listings.c.title).where(
        _listings.c.listing_id <= high_water,
        _listings.c.rentable_space_id.is_(None),
        _owner_exists,
    )
    if cursor is not None:
        candidates = candidates.where(_listings.c.listing_id > cursor)
    candidates = candidates.order_by(_listings.c.listing_id).limit(batch_size)
    if dialect == "postgresql":
        candidates = candidates.with_for_update(of=_listings, skip_locked=True)
    return candidates


def _run_pass(
    engine: Engine,
    high_water: int | None,
    batch_size: int,
    max_batches: int,
) -> PassResult:
    committed_batches = 0
    mapped_listings = 0
    cursor = None
    if high_water is not None:
        for _ in range(max_batches):
            with engine.begin() as connection:
                dialect = connection.dialect.name
                if dialect == "sqlite":
                    if connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1:
                        raise BackfillError("Fixture writes require SQLite foreign keys enabled.")
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                rows = connection.execute(
                    _candidate_query(high_water, cursor, batch_size, dialect=dialect),
                ).all()
                for row in rows:
                    title = (row.title or "").strip()
                    if not title or len(title) > 150 or "\x00" in title:
                        title = f"Legacy listing {row.listing_id}"
                    space_id = connection.scalar(
                        insert(_spaces).values(
                            landlord_id=row.landlord_id,
                            name=title,
                            origin="legacy_listing",
                        ).returning(_spaces.c.rentable_space_id),
                    )
                    linked = connection.execute(_LINK_LISTING, {
                        "space_id": space_id,
                        "listing_id": row.listing_id,
                        "landlord_id": row.landlord_id,
                    })
                    if linked.rowcount != 1:
                        raise BackfillError("A listing changed while linking. The batch was rolled back.")
            if not rows:
                break
            committed_batches += 1
            mapped_listings += len(rows)
            cursor = rows[-1].listing_id
    return PassResult(high_water, committed_batches, mapped_listings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite-fixture", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="Write to the synthetic fixture.")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--max-batches-per-pass", type=int, default=100)
    parser.add_argument("--catch-up-passes", type=int, default=1)
    args = parser.parse_args(argv)
    engine = None
    try:
        fixture = args.sqlite_fixture.resolve(strict=True)
        uri = fixture.as_uri()
        if not fixture.is_file() or not uri.startswith("file:///"):
            raise BackfillError("Supply an existing local synthetic SQLite fixture file.")
        engine = create_engine(URL.create(
            "sqlite+pysqlite",
            database=uri,
            query={"uri": "true", "mode": "rw" if args.execute else "ro"},
        ), hide_parameters=True)

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(connection, _record) -> None:
            connection.execute("PRAGMA foreign_keys=ON").close()

        report = run_backfill(
            engine, execute=args.execute, batch_size=args.batch_size,
            max_batches_per_pass=args.max_batches_per_pass,
            catch_up_passes=args.catch_up_passes,
        )
        print(json.dumps({**asdict(report), "complete": report.complete}, sort_keys=True))
        return 0 if not args.execute or report.complete else 2
    except (BackfillError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, SQLAlchemyError):
        print("Could not open the synthetic SQLite fixture.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Run a dry-run before resuming.", file=sys.stderr)
        return 130
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
