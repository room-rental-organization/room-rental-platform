import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.db.base import Base
from app.jobs import backfill_legacy_inventory as backfill
from app.models.area import Area
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.inventory import Property, RentableSpace
from app.models.lead import Lead, LeadDisputeHistory, LeadStageHistory
from app.models.listing import Listing, ListingPhoto
from app.models.listing_moderation import ListingModeration
from app.models.report import Report
from app.models.trust_verification import (
    TrustVerificationEvidence,
    TrustVerificationHistory,
    TrustVerificationRequest,
)
from app.models.user import User
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.services.inventory_service import InventoryService


DAY = date(2026, 12, 1)
ORIGINAL_UPDATED = datetime(2020, 1, 1)
LISTINGS = Listing.__table__
SPACES = RentableSpace.__table__


def seed_listing(connection, listing_id, *, owner=1, status="active", **changes):
    connection.execute(insert(Listing).values(**{
        "listing_id": listing_id,
        "landlord_id": owner,
        "area_id": 1,
        "title": "Synthetic private title",
        "description": "Synthetic private description",
        "room_type": "single_room",
        "monthly_rent": 2600,
        "deposit_amount": 1300,
        "address": "Synthetic private address",
        "google_place_id": "synthetic-private-place",
        "date_available": DAY,
        "availability_status": "occupied" if status == "taken" else "available",
        "status": status,
        "updated_at": ORIGINAL_UPDATED,
        **changes,
    }))


@pytest.fixture
def fixture_db(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'synthetic inventory.db').as_posix()}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON").close()

    try:
        Base.metadata.create_all(engine)
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE inventory_backfill_fixture (purpose TEXT PRIMARY KEY)",
            )
            connection.exec_driver_sql(
                "INSERT INTO inventory_backfill_fixture VALUES (?)", (backfill.FIXTURE_PURPOSE,),
            )
            connection.execute(insert(Area).values(area_id=1, name="Synthetic area"))
            connection.execute(insert(User), [
                {
                    "user_id": user_id, "full_name": f"Fixture user {user_id}",
                    "phone_no": f"070000000{user_id}", "email": f"user{user_id}@example.test",
                }
                for user_id in range(1, 5)
            ])
            seed_listing(connection, 10)
            seed_listing(connection, 20, owner=2, status="closed", title=" \t ")
            seed_listing(connection, 40, status="taken")
            seed_listing(connection, 75, status="removed")
        yield engine
    finally:
        engine.dispose()


def dependent_rows(connection):
    connection.execute(insert(ListingPhoto).values(
        photo_id=1, listing_id=10, url="https://example.test/fixture.jpg",
    ))
    connection.execute(insert(Vacancy), [
        {
            "vacancy_id": 1, "listing_id": 10, "availability_date": DAY,
            "monthly_rent": 4200, "status": "open", "completed_at": None,
            "created_at": ORIGINAL_UPDATED,
        },
        {
            "vacancy_id": 2, "listing_id": 40, "availability_date": DAY,
            "monthly_rent": 3900, "status": "filled", "completed_at": datetime(2026, 12, 2),
            "created_at": ORIGINAL_UPDATED,
        },
    ])
    connection.execute(insert(VacancyLifecycleEvent).values(
        event_id=1, vacancy_id=2, event_type="filled", previous_status="open",
        new_status="filled", actor_type="user", actor_user_id=1,
    ))
    connection.execute(insert(Occupancy).values(
        occupancy_id=1, listing_id=40, vacancy_id=2, tenant_id=3, move_in_date=DAY,
        monthly_rent=3900,
    ))
    connection.execute(insert(VacancyMatchExposure).values(
        exposure_id=1, tenant_id=3, vacancy_id=1, exposure_date=DAY,
    ))
    connection.execute(insert(ContactRequest), [
        {"request_id": 1, "tenant_id": 3, "listing_id": 10, "vacancy_id": 1,
         "status": "pending", "match_exposure_id": 1},
        {"request_id": 2, "tenant_id": 4, "listing_id": 40, "vacancy_id": 2,
         "status": "approved", "match_exposure_id": None},
    ])
    connection.execute(insert(ContactRequestHistory).values(
        history_id=1, request_id=2, actor_user_id=1, from_status="pending", to_status="approved",
    ))
    connection.execute(insert(Lead), [
        {"lead_id": 1, "contact_request_id": 1, "tenant_id": 3, "landlord_id": 1,
         "listing_id": 10, "vacancy_id": 1, "stage": "NEW",
         "dispute_status": "open", "billing_eligible": False},
        {"lead_id": 2, "contact_request_id": 2, "tenant_id": 4, "landlord_id": 1,
         "listing_id": 40, "vacancy_id": 2, "stage": "RENTED",
         "dispute_status": "none", "billing_eligible": True},
    ])
    connection.execute(insert(LeadStageHistory).values(
        history_id=1, lead_id=2, from_stage="INTERESTED", to_stage="RENTED", actor_user_id=1,
    ))
    connection.execute(insert(Report).values(
        report_id=1, lead_id=1, tenant_id=3, reason="inaccurate_info",
    ))
    connection.execute(insert(LeadDisputeHistory).values(
        history_id=1, lead_id=1, report_id=1, actor_user_id=3, action="opened",
    ))
    connection.execute(insert(ListingModeration).values(
        moderation_id=1, listing_id=10, admin_id=4, decision="approved",
    ))
    connection.execute(insert(TrustVerificationRequest).values(
        request_id=1, listing_id=10, user_id=1, verification_type="property_authorization",
        status="approved", evidence_statement="Synthetic evidence", reviewer_user_id=4,
    ))
    connection.execute(insert(TrustVerificationHistory).values(
        history_id=1, request_id=1, actor_type="user", actor_user_id=4, action="approved",
    ))
    connection.execute(insert(TrustVerificationEvidence).values(
        evidence_id=1, request_id=1, content_type="application/pdf", file_size_bytes=4,
        encrypted_content=b"fake",
    ))


def preserved_snapshot(connection):
    listing_columns = [col for col in LISTINGS.c if col.name != "rentable_space_id"]
    result = {"listings": connection.execute(
        select(*listing_columns).order_by(LISTINGS.c.listing_id),
    ).all()}
    for model in (
        ListingPhoto, Vacancy, VacancyLifecycleEvent, Occupancy, ContactRequest,
        ContactRequestHistory, Lead, LeadStageHistory, LeadDisputeHistory,
        VacancyMatchExposure, ListingModeration, TrustVerificationRequest,
        TrustVerificationHistory, TrustVerificationEvidence, Report,
    ):
        table = model.__table__
        result[table.name] = connection.execute(select(table).order_by(*table.primary_key)).all()
    return result


def test_dry_run_reports_aggregate_counts_without_writes_or_private_data(fixture_db):
    report = backfill.run_backfill(fixture_db)
    assert report.mode == "dry-run"
    assert report.before is report.after
    assert report.before.listing_count == report.before.eligible_unmapped == 4
    assert not report.passes
    with fixture_db.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(SPACES)) == 0
        assert connection.scalars(select(LISTINGS.c.rentable_space_id)).all() == [None] * 4
    assert "private" not in json.dumps(asdict(report))


def test_backfill_preserves_historical_rows_and_existing_mapping(fixture_db):
    with fixture_db.begin() as connection:
        property_id = connection.scalar(insert(Property).values(
            landlord_id=1, name="Synthetic property", client_request_id=UUID(int=1),
            create_request_hash=b"a" * 32,
        ).returning(Property.property_id))
        existing_space = connection.scalar(insert(RentableSpace).values(
            landlord_id=1, property_id=property_id, name="Confirmed", space_key="room-a",
            origin="manual", membership_confirmed_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            membership_confirmed_by_user_id=1, client_request_id=UUID(int=2),
            create_request_hash=b"b" * 32,
        ).returning(RentableSpace.rentable_space_id))
        connection.exec_driver_sql("UPDATE listings SET rentable_space_id=? WHERE listing_id=75", (existing_space,))
        dependent_rows(connection)
        before = preserved_snapshot(connection)
        old_space = connection.execute(
            select(SPACES).where(SPACES.c.rentable_space_id == existing_space),
        ).one()

    with Session(fixture_db) as session:
        capacity_before = InventoryService(session).summarize(1)
        assert (capacity_before.active_managed_spaces, capacity_before.unmapped_legacy_listings) == (1, 2)
        assert capacity_before.reconciliation_incomplete

    report = backfill.run_backfill(fixture_db, execute=True, batch_size=2)
    assert report.complete
    assert report.before.eligible_unmapped == 3
    with Session(fixture_db) as session:
        capacity_after = InventoryService(session).summarize(1)
        assert (capacity_after.active_managed_spaces, capacity_after.unmapped_legacy_listings) == (3, 0)
        assert capacity_after.provisional_spaces == 2
        assert capacity_after.reconciliation_incomplete  # Property membership is still provisional.
        foreign = InventoryService(session).summarize(2)
        assert (foreign.active_managed_spaces, foreign.provisional_spaces, foreign.unmapped_legacy_listings) == (1, 1, 0)
    assert report.after.mapped_provisional == 3 and report.after.mapped_other == 1
    assert report.after.orphan_legacy_spaces == 0
    with fixture_db.connect() as connection:
        assert preserved_snapshot(connection) == before
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.scalar(select(func.count()).select_from(Property)) == 1
        assert connection.execute(
            select(SPACES).where(SPACES.c.rentable_space_id == existing_space),
        ).one() == old_space
        links = connection.execute(
            select(
                LISTINGS.c.listing_id, SPACES.c.landlord_id, SPACES.c.property_id,
                SPACES.c.space_key, SPACES.c.membership_confirmed_at,
                SPACES.c.membership_confirmed_by_user_id, SPACES.c.name,
            ).join(SPACES, LISTINGS.c.rentable_space_id == SPACES.c.rentable_space_id)
            .where(SPACES.c.origin == "legacy_listing").order_by(LISTINGS.c.listing_id),
        ).all()
        assert links == [
            (10, 1, None, None, None, None, "Synthetic private title"),
            (20, 2, None, None, None, None, "Legacy listing 20"),
            (40, 1, None, None, None, None, "Synthetic private title"),
        ]
    rerun = backfill.run_backfill(fixture_db, execute=True)
    assert rerun.before == rerun.after == report.after
    assert sum(item.mapped_listings for item in rerun.passes) == 0


def test_batch_limits_leave_reconcilable_backlog(fixture_db):
    report = backfill.run_backfill(
        fixture_db, execute=True, batch_size=1, max_batches_per_pass=1, catch_up_passes=1,
    )
    assert [(item.committed_batches, item.mapped_listings) for item in report.passes] == [(1, 1), (1, 1)]
    assert report.after.eligible_unmapped == 2
    assert report.after.mapped_provisional == 2
    assert not report.complete


def test_catch_up_recaptures_high_water_and_revisits_lower_ids(fixture_db, monkeypatch):
    original = backfill._run_pass
    calls = 0

    def insert_between_passes(*args):
        nonlocal calls
        result = original(*args)
        calls += 1
        if calls == 1:
            with fixture_db.begin() as connection:
                seed_listing(connection, 5)
                seed_listing(connection, 99)
        return result

    monkeypatch.setattr(backfill, "_run_pass", insert_between_passes)
    report = backfill.run_backfill(fixture_db, execute=True, catch_up_passes=1)
    assert [item.high_water_listing_id for item in report.passes] == [75, 99]
    assert [item.mapped_listings for item in report.passes] == [4, 2]
    assert report.complete


def test_interruption_rolls_back_one_batch_and_repeat_resumes(fixture_db):
    update_count = 0

    def interrupt_mid_second_batch(_conn, _cursor, sql, _params, _context, _many):
        nonlocal update_count
        if sql.startswith("UPDATE listings SET rentable_space_id"):
            update_count += 1
            if update_count == 4:
                raise KeyboardInterrupt

    event.listen(fixture_db, "after_cursor_execute", interrupt_mid_second_batch)
    try:
        with pytest.raises(KeyboardInterrupt):
            backfill.run_backfill(fixture_db, execute=True, batch_size=2)
    finally:
        event.remove(fixture_db, "after_cursor_execute", interrupt_mid_second_batch)

    recovered = backfill.run_backfill(fixture_db).after
    assert recovered.eligible_unmapped == 2
    assert recovered.mapped_provisional == 2
    assert recovered.orphan_legacy_spaces == 0
    with fixture_db.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(SPACES)) == 2

    resumed = backfill.run_backfill(fixture_db, execute=True, batch_size=1)
    assert resumed.complete and resumed.after.mapped_provisional == 4



def test_failed_conditional_link_rolls_back_every_space_in_batch(fixture_db):
    with fixture_db.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TRIGGER ignore_second_link BEFORE UPDATE OF rentable_space_id ON listings "
            "WHEN OLD.listing_id = 20 BEGIN SELECT RAISE(IGNORE); END",
        )
    with pytest.raises(backfill.BackfillError, match="batch was rolled back"):
        backfill.run_backfill(fixture_db, execute=True, batch_size=2)
    recovered = backfill.run_backfill(fixture_db).after
    assert recovered.eligible_unmapped == 4
    assert recovered.mapped_provisional == recovered.orphan_legacy_spaces == 0


def test_reconciliation_flags_broken_and_cross_owner_links(fixture_db):
    with fixture_db.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        space_id = connection.scalar(insert(RentableSpace).values(
            landlord_id=2, name="Synthetic room", origin="legacy_listing",
        ).returning(RentableSpace.rentable_space_id))
        connection.exec_driver_sql("UPDATE listings SET rentable_space_id=? WHERE listing_id=10", (space_id,))
        connection.exec_driver_sql("UPDATE listings SET rentable_space_id=999 WHERE listing_id=75")
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    report = backfill.run_backfill(fixture_db)
    assert report.after.has_mapping_errors
    assert report.after.cross_owner_links == report.after.missing_space_links == 1
    assert report.after.eligible_unmapped == 2
    with pytest.raises(backfill.BackfillError, match="Existing inventory inconsistencies"):
        backfill.run_backfill(fixture_db, execute=True)


def test_two_sqlite_workers_do_not_duplicate_spaces(fixture_db):
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(backfill.run_backfill, fixture_db, execute=True, batch_size=1) for _ in range(2)]
        mapped = sum(item.mapped_listings for worker in workers for item in worker.result().passes)

    assert mapped == 4
    report = backfill.run_backfill(fixture_db)
    assert report.complete and report.after.mapped_provisional == 4


def test_orphan_legacy_space_is_reported_and_execution_stops(fixture_db):
    with fixture_db.begin() as connection:
        connection.execute(insert(RentableSpace).values(
            landlord_id=1, name="Orphan", origin="legacy_listing",
        ))
    preview = backfill.run_backfill(fixture_db)
    assert preview.after.has_mapping_errors
    assert preview.after.orphan_legacy_spaces == 1
    with pytest.raises(backfill.BackfillError, match="Existing inventory inconsistencies"):
        backfill.run_backfill(fixture_db, execute=True)


def test_missing_owner_is_reported_and_skipped(fixture_db):
    with fixture_db.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        seed_listing(connection, 100, owner=999)
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    report = backfill.run_backfill(fixture_db, execute=True)
    assert report.after.unmapped_without_owner == 1
    assert report.after.eligible_unmapped == 0
    assert report.after.listing_count == 5
    assert not report.complete


def test_cli_reads_local_fixture_and_requires_explicit_execute(fixture_db, capsys):
    path = fixture_db.url.database
    assert backfill.main(["--sqlite-fixture", path]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "dry-run"
    assert backfill.run_backfill(fixture_db).before.eligible_unmapped == 4

    args = ["--sqlite-fixture", path, "--execute", "--batch-size", "1",
            "--max-batches-per-pass", "1", "--catch-up-passes", "0"]
    assert backfill.main(args) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "execute"
    assert report["after"]["eligible_unmapped"] == 3


def test_cli_neither_creates_missing_file_nor_executes_unmarked_file(fixture_db, tmp_path, capsys):
    missing = tmp_path / "missing.db"
    assert backfill.main(["--sqlite-fixture", str(missing), "--execute"]) == 1
    assert not missing.exists()
    with fixture_db.begin() as connection:
        connection.exec_driver_sql("DROP TABLE inventory_backfill_fixture")
    assert backfill.main(["--sqlite-fixture", fixture_db.url.database, "--execute"]) == 1
    assert "marker missing" in capsys.readouterr().err
    with fixture_db.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(SPACES)) == 0


def test_postgresql_is_gated_before_any_connection():
    class BlockedPostgresEngine:
        dialect = postgresql.dialect()

        def connect(self):
            pytest.fail("PostgreSQL guard must precede all connections")

    with pytest.raises(backfill.BackfillError, match="synthetic SQLite"):
        backfill.run_backfill(BlockedPostgresEngine(), execute=True)


def test_postgresql_candidate_statement_locks_only_listings_offline():
    sql = str(backfill._candidate_query(100, 10, 5, dialect="postgresql").compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
    ))
    assert "listings.rentable_space_id IS NULL" in sql
    assert "listings.listing_id <= 100" in sql
    assert "listings.listing_id > 10" in sql
    assert "ORDER BY listings.listing_id" in sql
    assert "LIMIT 5 FOR UPDATE OF listings SKIP LOCKED" in " ".join(sql.split())


@pytest.mark.parametrize("options", [
    {"batch_size": 0}, {"max_batches_per_pass": 1001}, {"catch_up_passes": -1},
])
def test_invalid_processing_bounds_rejected(fixture_db, options):
    with pytest.raises(ValueError):
        backfill.run_backfill(fixture_db, **options)
