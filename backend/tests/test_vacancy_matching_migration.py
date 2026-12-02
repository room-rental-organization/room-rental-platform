import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect


class VacancyMatchingMigrationTests(unittest.TestCase):
    @staticmethod
    def load_migration() -> dict[str, object]:
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261201_04_matching_query_indexes.py"
        )
        return runpy.run_path(str(migration_path))

    def test_upgrade_adds_matching_indexes_and_downgrade_removes_them(
        self,
    ) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_migration()

        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE listing_moderation ("
                "listing_id INTEGER NOT NULL, "
                "decided_at DATETIME NOT NULL, "
                "moderation_id INTEGER PRIMARY KEY)",
            )
            connection.exec_driver_sql(
                "CREATE TABLE vacancies ("
                "availability_date DATE NOT NULL, "
                "listing_id INTEGER NOT NULL, "
                "status VARCHAR(16) NOT NULL)",
            )

            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            moderation_indexes = {
                index["name"]: index
                for index in inspect(connection).get_indexes(
                    "listing_moderation",
                )
            }
            vacancy_indexes = {
                index["name"]: index
                for index in inspect(connection).get_indexes("vacancies")
            }
            self.assertEqual(
                moderation_indexes["listing_moderation_latest_idx"][
                    "column_names"
                ],
                ["listing_id", "decided_at", "moderation_id"],
            )
            self.assertEqual(
                vacancy_indexes["vacancies_open_availability_listing_idx"][
                    "column_names"
                ],
                ["availability_date", "listing_id"],
            )
            self.assertTrue(
                vacancy_indexes["vacancies_open_availability_listing_idx"][
                    "dialect_options"
                ]["sqlite_where"]
                is not None,
            )

            with Operations.context(MigrationContext.configure(connection)):
                migration["downgrade"]()

            self.assertEqual(inspect(connection).get_indexes("vacancies"), [])
            self.assertEqual(
                inspect(connection).get_indexes("listing_moderation"),
                [],
            )

        engine.dispose()

    def test_migration_revision_follows_tenant_profile_head(self) -> None:
        migration = self.load_migration()

        self.assertEqual(migration["revision"], "20261201_04")
        self.assertEqual(migration["down_revision"], "20261201_03")


if __name__ == "__main__":
    unittest.main()
