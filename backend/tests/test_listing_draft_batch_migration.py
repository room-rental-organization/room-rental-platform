import io
import runpy
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from app.models.listing_draft_batch import ListingDraftBatchReceipt


@pytest.fixture
def migration():
    path = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20261207_02_listing_draft_batch_receipts.py"
    return runpy.run_path(str(path))


@pytest.fixture
def connection():
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as db:
            db.exec_driver_sql("PRAGMA foreign_keys=ON")
            db.exec_driver_sql("CREATE TABLE users (user_id INTEGER PRIMARY KEY)")
            db.exec_driver_sql(
                "CREATE TABLE properties (property_id INTEGER PRIMARY KEY, landlord_id INTEGER NOT NULL "
                "REFERENCES users(user_id), UNIQUE(property_id, landlord_id))"
            )
            db.exec_driver_sql("CREATE TABLE listings (listing_id INTEGER PRIMARY KEY)")
            db.exec_driver_sql("INSERT INTO listings VALUES (19)")
            db.exec_driver_sql("INSERT INTO users VALUES (1), (2)")
            db.exec_driver_sql("INSERT INTO properties VALUES (11, 1), (12, 2)")
            db.commit()
            yield db
    finally:
        engine.dispose()


def apply(connection, step):
    with Operations.context(MigrationContext.configure(connection)):
        step()
    connection.commit()


def insert(connection, owner=1, property_id=11, digest=None, version=1, result='[{"rentable_space_id":1,"listing_id":2}]'):
    connection.exec_driver_sql(
        "INSERT INTO listing_draft_batch_receipts"
        " (landlord_id, property_id, client_request_id, request_digest, digest_version, result)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (owner, property_id, "00000000000000000000000000000001", bytes(32) if digest is None else digest, version, result),
    )


@pytest.mark.parametrize("override", [
    {"digest": bytes(31)}, {"owner": 2}, {"owner": 4}, {"version": 0}, {"version": None},
    {"result": None}, {"result": "null"}, {"result": "{}"}, {"result": "[]"}, {"result": "[0,"},
    {"result": "[" + ",".join("0" for _ in range(11)) + "]"},
])
def test_receipt_constraints(connection, migration, override):
    apply(connection, migration["upgrade"])
    with pytest.raises(IntegrityError):
        insert(connection, **override)
    connection.rollback()
    assert connection.exec_driver_sql("SELECT count(*) FROM listing_draft_batch_receipts").scalar_one() == 0


def test_receipt_upgrade_and_guarded_downgrade(connection, migration):
    apply(connection, migration["upgrade"])
    assert connection.exec_driver_sql("SELECT * FROM listings").all() == [(19,)]
    assert (inspect(connection).get_pk_constraint("listing_draft_batch_receipts")["constrained_columns"]
            == ["landlord_id", "client_request_id"])
    insert(connection)
    insert(connection, owner=2, property_id=12)
    connection.commit()
    with pytest.raises(IntegrityError):
        insert(connection)
    connection.rollback()
    with pytest.raises(IntegrityError, match="receipts are immutable"):
        connection.exec_driver_sql("UPDATE listing_draft_batch_receipts SET result = '[{}]'")
    connection.rollback()
    with pytest.raises(RuntimeError, match="while listing draft batch receipts exist"):
        apply(connection, migration["downgrade"])
    connection.rollback()
    assert connection.exec_driver_sql("SELECT count(*) FROM listing_draft_batch_receipts").scalar_one() == 2
    connection.exec_driver_sql("DELETE FROM listing_draft_batch_receipts")
    connection.commit()
    apply(connection, migration["downgrade"])
    assert not inspect(connection).has_table("listing_draft_batch_receipts")
    assert connection.exec_driver_sql("SELECT * FROM listings").all() == [(19,)]
    assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_postgresql_receipt_ddl_compiles_without_a_database(migration):
    output = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(context):
        migration["upgrade"]()
        with pytest.raises(RuntimeError, match="requires a live emptiness check"):
            migration["downgrade"]()
    migration_ddl = output.getvalue()
    model_ddl = str(CreateTable(ListingDraftBatchReceipt.__table__).compile(dialect=postgresql.dialect()))
    for ddl in (migration_ddl, model_ddl):
        assert "client_request_id UUID NOT NULL" in ddl
        assert "request_digest BYTEA NOT NULL" in ddl
        assert "created_at TIMESTAMP WITH TIME ZONE" in ddl
        assert "result JSONB NOT NULL" in ddl
        assert "length(request_digest) = 32" in ddl
        assert "PRIMARY KEY (landlord_id, client_request_id)" in ddl
        assert "FOREIGN KEY(property_id, landlord_id) REFERENCES properties (property_id, landlord_id)" in ddl
        assert "jsonb_array_length(result)" in ddl
    assert "CREATE INDEX listing_draft_batch_receipts_property_owner_idx" in migration_ddl
    assert "CREATE TRIGGER listing_draft_batch_receipts_immutable BEFORE UPDATE" in migration_ddl

