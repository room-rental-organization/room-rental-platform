import io
import runpy
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex, CreateTable

from app.models.inventory import Property, RentableSpace
from app.models.listing import Listing


@pytest.fixture
def migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations" / "versions" / "20261207_01_inventory_foundation.py"
    )
    return runpy.run_path(str(path))


@pytest.fixture
def legacy_connection():
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.exec_driver_sql("CREATE TABLE users (user_id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql("CREATE TABLE areas (area_id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql(
                "CREATE TABLE listings ("
                "listing_id INTEGER PRIMARY KEY, "
                "landlord_id INTEGER NOT NULL REFERENCES users(user_id), "
                "title VARCHAR(150) NOT NULL, "
                "CONSTRAINT listings_title_check CHECK (length(title) > 0))",
            )
            connection.exec_driver_sql("CREATE INDEX listings_owner_idx ON listings(landlord_id)")
            connection.exec_driver_sql("INSERT INTO users VALUES (1), (2)")
            connection.exec_driver_sql("INSERT INTO areas VALUES (9)")
            connection.exec_driver_sql("INSERT INTO listings VALUES (11, 1, 'Existing'), (12, 2, 'Other')")
            for table in (
                "vacancies", "occupancies", "contact_requests", "leads",
                "listing_moderation", "trust_verification_requests",
            ):
                # Exercise incoming references, including the risk of cascades on a batch rebuild.
                connection.exec_driver_sql(
                    f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, "
                    "listing_id INTEGER REFERENCES listings(listing_id) ON DELETE CASCADE)",
                )
                connection.exec_driver_sql(f"INSERT INTO {table} VALUES (1, 11)")
            connection.commit()
            yield connection
    finally:
        engine.dispose()


def apply(connection, step):
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with Operations.context(MigrationContext.configure(connection)):
        step()
    connection.commit()
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def rental_snapshot(connection, inspector):
    return {
        table: connection.exec_driver_sql(f"SELECT * FROM {table} ORDER BY id").all()
        for table in inspector.get_table_names()
        if table not in {"users", "areas", "listings", "properties", "rentable_spaces"}
    }


def test_upgrade_and_empty_downgrade_preserve_existing_rows(migration, legacy_connection):
    connection = legacy_connection
    before = rental_snapshot(connection, inspect(connection))
    apply(connection, migration["upgrade"])
    inspector = inspect(connection)
    assert connection.exec_driver_sql("SELECT * FROM listings ORDER BY listing_id").all() == [
        (11, 1, "Existing", None), (12, 2, "Other", None),
    ]
    assert rental_snapshot(connection, inspector) == before
    assert connection.exec_driver_sql("SELECT count(*) FROM properties").scalar_one() == 0
    assert connection.exec_driver_sql("SELECT count(*) FROM rentable_spaces").scalar_one() == 0
    assert {item["name"] for item in inspector.get_indexes("listings")} == {"listings_owner_idx"}
    assert {item["name"] for item in inspector.get_check_constraints("listings")} == {"listings_title_check"}
    connection.commit()

    apply(connection, migration["downgrade"])
    inspector = inspect(connection)
    assert not inspector.has_table("properties")
    assert not inspector.has_table("rentable_spaces")
    assert connection.exec_driver_sql("SELECT * FROM listings ORDER BY listing_id").all() == [
        (11, 1, "Existing"), (12, 2, "Other"),
    ]
    assert rental_snapshot(connection, inspector) == before


def test_migrated_owner_constraints_and_populated_downgrade_guard(migration, legacy_connection):
    connection = legacy_connection
    apply(connection, migration["upgrade"])
    connection.exec_driver_sql(
        "INSERT INTO properties (landlord_id, name, client_request_id, create_request_hash) "
        "VALUES (1, 'Test property', '00000000000000000000000000000001', zeroblob(32))",
    )
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        connection.exec_driver_sql(
            "INSERT INTO rentable_spaces "
            "(landlord_id, property_id, name, space_key, origin, membership_confirmed_at, "
            "membership_confirmed_by_user_id) "
            "VALUES (2, 1, 'Room', 'room-1', 'legacy_listing', CURRENT_TIMESTAMP, 2)",
        )
    connection.exec_driver_sql(
        "INSERT INTO rentable_spaces (landlord_id, name, origin) VALUES (1, 'Legacy room', 'legacy_listing')",
    )
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        connection.exec_driver_sql("UPDATE listings SET rentable_space_id=1 WHERE listing_id=12")
    connection.exec_driver_sql("UPDATE listings SET rentable_space_id=1 WHERE listing_id=11")
    with pytest.raises(IntegrityError, match="UNIQUE"):
        connection.exec_driver_sql(
            "INSERT INTO listings (listing_id, landlord_id, title, rentable_space_id) "
            "VALUES (13, 1, 'Another', 1)",
        )
    connection.commit()
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with Operations.context(MigrationContext.configure(connection)):
        with pytest.raises(RuntimeError, match="inventory records exist"):
            migration["downgrade"]()
    assert inspect(connection).has_table("rentable_spaces")


def test_sqlite_guard_rejects_batch_with_incoming_foreign_keys(migration, legacy_connection):
    with Operations.context(MigrationContext.configure(legacy_connection)):
        with pytest.raises(RuntimeError, match="Disable SQLite foreign_keys"):
            migration["upgrade"]()
    assert not inspect(legacy_connection).has_table("properties")


def test_postgresql_ddl_compiles_with_owner_and_type_constraints(migration):
    buffer = io.StringIO()
    dialect = postgresql.dialect()
    context = MigrationContext.configure(
        dialect=dialect, opts={"as_sql": True, "output_buffer": buffer},
    )
    with Operations.context(context):
        migration["upgrade"]()
    migration_sql = buffer.getvalue()
    inventory_sql = "\n".join(
        str(CreateTable(table).compile(dialect=dialect))
        for table in (Property.__table__, RentableSpace.__table__, Listing.__table__)
    )
    for sql in (inventory_sql, migration_sql):
        assert 'space_key COLLATE "C" ~' in sql
        assert "GENERATED ALWAYS AS IDENTITY" in sql
        assert "TIMESTAMP WITH TIME ZONE" in sql
        assert "client_request_id UUID" in sql
        assert "create_request_hash BYTEA" in sql
        assert "FOREIGN KEY(property_id, landlord_id) REFERENCES properties (property_id, landlord_id)" in sql
        assert "FOREIGN KEY(rentable_space_id, landlord_id) REFERENCES rentable_spaces (rentable_space_id, landlord_id)" in sql
        assert "listings_rentable_space_key UNIQUE" in sql
    index = next(i for i in RentableSpace.__table__.indexes if i.unique)
    for sql in (str(CreateIndex(index).compile(dialect=dialect)), migration_sql):
        assert (
            "CREATE UNIQUE INDEX rentable_spaces_property_space_key_idx "
            "ON rentable_spaces (property_id, space_key) WHERE property_id IS NOT NULL"
        ) in sql
