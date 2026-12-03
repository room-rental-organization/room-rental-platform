import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError


class TenantRentalProfileMigrationTests(unittest.TestCase):
    @staticmethod
    def load_migration() -> dict[str, object]:
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261201_03_tenant_rental_profiles.py"
        )
        return runpy.run_path(str(migration_path))

    @staticmethod
    def create_base_schema(connection) -> None:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql(
            "CREATE TABLE users (user_id INTEGER PRIMARY KEY)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE roles (role_id INTEGER PRIMARY KEY, name TEXT UNIQUE)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE user_roles ("
            "user_id INTEGER NOT NULL, role_id INTEGER NOT NULL, "
            "PRIMARY KEY (user_id, role_id), "
            "FOREIGN KEY (user_id) REFERENCES users (user_id), "
            "FOREIGN KEY (role_id) REFERENCES roles (role_id))",
        )
        connection.exec_driver_sql(
            "CREATE TABLE areas (area_id INTEGER PRIMARY KEY, name TEXT UNIQUE)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE amenities ("
            "amenity_id INTEGER PRIMARY KEY, name TEXT UNIQUE)",
        )
        connection.execute(
            text(
                "INSERT INTO users (user_id) VALUES (1), (2), (3)",
            ),
        )
        connection.execute(
            text(
                "INSERT INTO roles (role_id, name) "
                "VALUES (10, 'tenant'), (20, 'landlord')",
            ),
        )
        connection.execute(
            text(
                "INSERT INTO user_roles (user_id, role_id) "
                "VALUES (1, 10), (2, 20), (3, 10)",
            ),
        )
        connection.execute(
            text("INSERT INTO areas (area_id, name) VALUES (100, 'Central')"),
        )
        connection.execute(
            text(
                "INSERT INTO amenities (amenity_id, name) "
                "VALUES (200, 'Parking')",
            ),
        )

    def test_upgrade_constraints_backfill_and_safe_downgrade(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_migration()

        with engine.begin() as connection:
            self.create_base_schema(connection)
            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            inspector = inspect(connection)
            self.assertTrue(
                {
                    "tenant_rental_profiles",
                    "tenant_rental_profile_locations",
                    "tenant_rental_profile_amenities",
                }.issubset(inspector.get_table_names()),
            )
            self.assertIn(
                "tenant_rental_profiles_status_consent_idx",
                {
                    index["name"]
                    for index in inspector.get_indexes(
                        "tenant_rental_profiles",
                    )
                },
            )
            self.assertIn(
                "tenant_rental_profile_locations_area_idx",
                {
                    index["name"]
                    for index in inspector.get_indexes(
                        "tenant_rental_profile_locations",
                    )
                },
            )

            profiles = connection.execute(
                text(
                    "SELECT tenant_id, participation_status, consent_version, "
                    "consented_at FROM tenant_rental_profiles "
                    "ORDER BY tenant_id",
                ),
            ).all()
            self.assertEqual(
                [(row.tenant_id, row.participation_status) for row in profiles],
                [(1, "inactive"), (3, "inactive")],
            )
            self.assertTrue(
                all(
                    row.consent_version is None and row.consented_at is None
                    for row in profiles
                ),
            )

            profile_id = connection.execute(
                text(
                    "SELECT profile_id FROM tenant_rental_profiles "
                    "WHERE tenant_id = 1",
                ),
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO tenant_rental_profile_locations "
                    "(profile_id, area_id) VALUES (:profile_id, 100)",
                ),
                {"profile_id": profile_id},
            )
            connection.execute(
                text(
                    "INSERT INTO tenant_rental_profile_amenities "
                    "(profile_id, amenity_id) VALUES (:profile_id, 200)",
                ),
                {"profile_id": profile_id},
            )

            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO tenant_rental_profiles (tenant_id) "
                        "VALUES (1)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO tenant_rental_profiles (tenant_id) "
                        "VALUES (999)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "UPDATE tenant_rental_profiles "
                        "SET participation_status = 'active' "
                        "WHERE tenant_id = 1",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "UPDATE tenant_rental_profiles SET minimum_budget = "
                        "6000, maximum_budget = 5000 WHERE tenant_id = 1",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "UPDATE tenant_rental_profiles "
                        "SET preferred_room_type = 'penthouse' "
                        "WHERE tenant_id = 1",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "UPDATE tenant_rental_profiles "
                        "SET expected_duration_months = 61 "
                        "WHERE tenant_id = 1",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO tenant_rental_profile_locations "
                        "(profile_id, area_id) VALUES (:profile_id, 999)",
                    ),
                    {"profile_id": profile_id},
                )

            connection.execute(
                text(
                    "DELETE FROM tenant_rental_profile_locations "
                    "WHERE profile_id = :profile_id",
                ),
                {"profile_id": profile_id},
            )
            connection.execute(
                text(
                    "DELETE FROM tenant_rental_profile_amenities "
                    "WHERE profile_id = :profile_id",
                ),
                {"profile_id": profile_id},
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration["downgrade"]()

            self.assertFalse(
                inspect(connection).has_table("tenant_rental_profiles"),
            )

        engine.dispose()

    def test_downgrade_preserves_profile_and_consent_data(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_migration()

        with engine.begin() as connection:
            self.create_base_schema(connection)
            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            connection.execute(
                text(
                    "UPDATE tenant_rental_profiles "
                    "SET consent_version = 'terms-1', "
                    "consented_at = '2026-12-01 08:00:00' "
                    "WHERE tenant_id = 1",
                ),
            )
            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError, "profile data"):
                    migration["downgrade"]()

            self.assertTrue(
                inspect(connection).has_table("tenant_rental_profiles"),
            )

        engine.dispose()

    def test_migration_revision_follows_current_vacancy_head(self) -> None:
        migration = self.load_migration()

        self.assertEqual(migration["revision"], "20261201_03")
        self.assertEqual(migration["down_revision"], "20261201_02")


if __name__ == "__main__":
    unittest.main()
