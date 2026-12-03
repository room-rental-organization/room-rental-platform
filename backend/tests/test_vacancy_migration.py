import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError


class VacancyMigrationTests(unittest.TestCase):
    @staticmethod
    def load_migration() -> dict[str, object]:
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261124_26_room_vacancy_foundation.py"
        )
        return runpy.run_path(str(migration_path))

    @staticmethod
    def load_enquiry_link_migration() -> dict[str, object]:
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261201_01_link_vacancies_to_enquiries.py"
        )
        return runpy.run_path(str(migration_path))

    @staticmethod
    def load_vacancy_event_migration() -> dict[str, object]:
        migration_path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261201_02_vacancy_lifecycle_event_history.py"
        )
        return runpy.run_path(str(migration_path))

    @staticmethod
    def create_enquiry_link_base(connection) -> None:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql(
            "CREATE TABLE users (user_id INTEGER PRIMARY KEY)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE listings (listing_id INTEGER PRIMARY KEY)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE vacancies ("
            "vacancy_id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL)",
        )
        connection.exec_driver_sql(
            "CREATE TABLE occupancies ("
            "occupancy_id INTEGER PRIMARY KEY, vacancy_id INTEGER NOT NULL, "
            "listing_id INTEGER NOT NULL, tenant_id INTEGER NOT NULL, "
            "CONSTRAINT occupancies_vacancy_id_fkey "
            "FOREIGN KEY (vacancy_id) REFERENCES vacancies (vacancy_id))",
        )
        connection.exec_driver_sql(
            "CREATE TABLE contact_requests ("
            "request_id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL, "
            "tenant_id INTEGER NOT NULL, status VARCHAR(16) NOT NULL, "
            "requested_at DATETIME NOT NULL, "
            "CONSTRAINT contact_requests_status_check CHECK "
            "(status IN ('pending', 'approved', 'rejected', 'cancelled')))",
        )
        connection.exec_driver_sql(
            "CREATE TABLE leads ("
            "lead_id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL, "
            "contact_request_id INTEGER NOT NULL, stage VARCHAR(24) NOT NULL)",
        )

    def test_upgrade_creates_relationships_and_constraints(self) -> None:
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
        )
        migration = self.load_migration()

        with engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.execute(
                text(
                    "CREATE TABLE users ("
                    "user_id INTEGER PRIMARY KEY"
                    ")",
                ),
            )
            connection.execute(
                text(
                    "CREATE TABLE listings ("
                    "listing_id INTEGER PRIMARY KEY"
                    ")",
                ),
            )
            connection.execute(text("INSERT INTO users (user_id) VALUES (7)"))
            connection.execute(
                text("INSERT INTO listings (listing_id) VALUES (12)"),
            )

            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            inspector = inspect(connection)
            self.assertTrue(inspector.has_table("vacancies"))
            self.assertTrue(inspector.has_table("occupancies"))

            vacancy_columns = {
                column["name"]
                for column in inspector.get_columns("vacancies")
            }
            self.assertTrue(
                {
                    "listing_id",
                    "availability_date",
                    "monthly_rent",
                    "status",
                    "expires_at",
                    "completed_at",
                    "created_at",
                    "updated_at",
                }.issubset(vacancy_columns),
            )

            connection.execute(
                text(
                    "INSERT INTO vacancies "
                    "(listing_id, availability_date, monthly_rent, status) "
                    "VALUES (12, '2026-12-15', 4500.00, 'open')"
                ),
            )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO vacancies "
                        "(listing_id, availability_date, monthly_rent, status) "
                        "VALUES (12, '2027-01-15', 4700.00, 'upcoming')"
                    ),
                )

            connection.execute(
                text(
                    "INSERT INTO occupancies "
                    "(vacancy_id, listing_id, tenant_id, move_in_date, "
                    "monthly_rent) VALUES (1, 12, 7, '2026-12-15', 4500.00)"
                ),
            )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO occupancies "
                        "(vacancy_id, listing_id, tenant_id, move_in_date, "
                        "monthly_rent) VALUES (1, 12, 7, "
                        "'2026-12-16', 4500.00)"
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO occupancies "
                        "(vacancy_id, listing_id, tenant_id, move_in_date, "
                        "monthly_rent) VALUES (99, 12, 7, "
                        "'2026-12-15', 4500.00)"
                    ),
                )

            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError, "Cannot downgrade"):
                    migration["downgrade"]()

            connection.execute(text("DELETE FROM occupancies"))
            connection.execute(
                text(
                    "DELETE FROM vacancies "
                    "WHERE listing_id = 12"
                ),
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration["downgrade"]()

            inspector = inspect(connection)
            self.assertFalse(inspector.has_table("vacancies"))
            self.assertFalse(inspector.has_table("occupancies"))

        engine.dispose()

    def test_multiple_historical_vacancies_are_allowed(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_migration()

        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE users (user_id INTEGER PRIMARY KEY)"),
            )
            connection.execute(
                text("CREATE TABLE listings (listing_id INTEGER PRIMARY KEY)"),
            )
            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            connection.execute(
                text(
                    "INSERT INTO vacancies "
                    "(listing_id, availability_date, monthly_rent, "
                    "status, created_at, completed_at) VALUES "
                    "(12, '2025-01-01', 4000, 'filled', "
                    "'2025-01-01 10:00:00', '2025-01-10 10:00:00'), "
                    "(12, '2026-01-01', 4200, 'cancelled', "
                    "'2026-01-01 10:00:00', '2026-01-10 10:00:00')"
                ),
            )
            count = connection.execute(
                text("SELECT COUNT(*) FROM vacancies"),
            ).scalar_one()
            self.assertEqual(count, 2)

        engine.dispose()

    def test_enquiry_link_upgrade_constraints_and_safe_downgrade(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_enquiry_link_migration()

        with engine.begin() as connection:
            self.create_enquiry_link_base(connection)
            connection.execute(text("INSERT INTO users VALUES (7)"))
            connection.execute(text("INSERT INTO users VALUES (8)"))
            connection.execute(text("INSERT INTO listings VALUES (12)"))
            connection.execute(text("INSERT INTO vacancies VALUES (21, 12)"))
            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            inspector = inspect(connection)
            self.assertTrue(inspector.has_table("contact_request_history"))
            self.assertIn(
                "contact_requests_vacancy_listing_fkey",
                {
                    foreign_key["name"]
                    for foreign_key in inspector.get_foreign_keys(
                        "contact_requests",
                    )
                },
            )
            self.assertIn(
                "occupancies_vacancy_listing_fkey",
                {
                    foreign_key["name"]
                    for foreign_key in inspector.get_foreign_keys(
                        "occupancies",
                    )
                },
            )

            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO contact_requests "
                        "(request_id, listing_id, vacancy_id, tenant_id, "
                        "status, requested_at) "
                        "VALUES (5, 13, 21, 7, 'pending', CURRENT_TIMESTAMP)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO contact_requests "
                        "(request_id, listing_id, vacancy_id, tenant_id, "
                        "status, requested_at, closed_at, closure_reason) "
                        "VALUES (6, 12, 21, 7, 'closed', CURRENT_TIMESTAMP, "
                        "NULL, NULL)",
                    ),
                )

            connection.execute(
                text(
                    "INSERT INTO contact_requests "
                    "(request_id, listing_id, vacancy_id, tenant_id, status, "
                    "requested_at) VALUES "
                    "(5, 12, 21, 7, 'pending', CURRENT_TIMESTAMP)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO leads "
                    "(lead_id, listing_id, vacancy_id, contact_request_id, "
                    "stage) VALUES (9, 12, 21, 5, 'INTERESTED')",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO occupancies "
                    "(occupancy_id, vacancy_id, listing_id, tenant_id) "
                    "VALUES (1, 21, 12, 7)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO contact_request_history "
                    "(request_id, from_status, to_status, actor_user_id) "
                    "VALUES (5, NULL, 'pending', 7)",
                ),
            )
            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError, "Cannot downgrade"):
                    migration["downgrade"]()

            connection.execute(text("DELETE FROM occupancies"))
            connection.execute(text("DELETE FROM leads"))
            connection.execute(text("DELETE FROM contact_request_history"))
            connection.execute(text("DELETE FROM contact_requests"))
            with Operations.context(MigrationContext.configure(connection)):
                migration["downgrade"]()

            inspector = inspect(connection)
            self.assertFalse(inspector.has_table("contact_request_history"))
            self.assertNotIn(
                "vacancy_id",
                {column["name"] for column in inspector.get_columns("leads")},
            )

        engine.dispose()

    def test_vacancy_event_upgrade_and_data_preserving_downgrade(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_vacancy_event_migration()

        with engine.begin() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            connection.exec_driver_sql(
                "CREATE TABLE users (user_id INTEGER PRIMARY KEY)",
            )
            connection.exec_driver_sql(
                "CREATE TABLE vacancies (vacancy_id INTEGER PRIMARY KEY)",
            )
            connection.exec_driver_sql("INSERT INTO users VALUES (7)")
            connection.exec_driver_sql("INSERT INTO vacancies VALUES (21)")
            with Operations.context(MigrationContext.configure(connection)):
                migration["upgrade"]()

            inspector = inspect(connection)
            self.assertTrue(inspector.has_table("vacancy_events"))
            self.assertIn(
                "vacancy_events_vacancy_time_idx",
                {index["name"] for index in inspector.get_indexes("vacancy_events")},
            )
            self.assertEqual(
                {
                    foreign_key["referred_table"]
                    for foreign_key in inspector.get_foreign_keys(
                        "vacancy_events",
                    )
                },
                {"vacancies", "users"},
            )
            self.assertEqual(
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM vacancy_events",
                ).scalar_one(),
                0,
            )

            connection.exec_driver_sql(
                "INSERT INTO vacancy_events "
                "(event_id, vacancy_id, event_type, previous_status, "
                "new_status, actor_type, actor_user_id, event_metadata) "
                "VALUES (1, 21, 'opened', 'upcoming', 'open', 'user', 7, "
                "'{\"changed_fields\": []}')",
            )
            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError, "event history exists"):
                    migration["downgrade"]()

            self.assertEqual(
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM vacancy_events",
                ).scalar_one(),
                1,
            )
            connection.exec_driver_sql("DELETE FROM vacancy_events")
            with Operations.context(MigrationContext.configure(connection)):
                migration["downgrade"]()
            self.assertFalse(inspect(connection).has_table("vacancy_events"))

        engine.dispose()


if __name__ == "__main__":
    unittest.main()
