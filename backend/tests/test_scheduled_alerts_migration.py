import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text


class ScheduledAlertsMigrationTests(unittest.TestCase):
    @staticmethod
    def load_migration(name: str) -> dict[str, object]:
        path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / name
        )
        return runpy.run_path(str(path))

    @staticmethod
    def apply_migration(connection, migration, action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def migrate_to_10(self, connection) -> None:
        for statement in (
            "CREATE TABLE users (user_id INTEGER PRIMARY KEY)",
            "CREATE TABLE listings (listing_id INTEGER PRIMARY KEY)",
            "CREATE TABLE rental_interests "
            "(interest_id INTEGER PRIMARY KEY)",
            "CREATE TABLE vacancies (vacancy_id INTEGER PRIMARY KEY)",
            "CREATE TABLE saved_searches ("
            "saved_search_id INTEGER PRIMARY KEY, "
            "alerts_enabled BOOLEAN NOT NULL DEFAULT 0, "
            "alerts_opted_in_at DATETIME)",
            "CREATE TABLE tenant_rental_profiles "
            "(profile_id INTEGER PRIMARY KEY)",
            "CREATE TABLE contact_requests (request_id INTEGER PRIMARY KEY)",
            "CREATE TABLE leads (lead_id INTEGER PRIMARY KEY)",
        ):
            connection.execute(text(statement))
        connection.execute(text("INSERT INTO users VALUES (1)"))
        connection.execute(text("INSERT INTO listings VALUES (10)"))
        connection.execute(text("INSERT INTO vacancies VALUES (30)"))
        connection.execute(text("INSERT INTO contact_requests VALUES (41)"))
        connection.execute(text("INSERT INTO leads VALUES (25)"))

        for name in (
            "20261111_19_rental_interest_notifications.py",
            "20261201_05_notification_outbox.py",
            "20261201_06_notification_delivery_attempts.py",
            "20261201_08_notification_worker_heartbeat.py",
            "20261201_09_notification_delivery_channels.py",
            "20261201_10_user_notification_preferences.py",
        ):
            self.apply_migration(
                connection,
                self.load_migration(name),
                "upgrade",
            )

    def create_engine_with_foreign_keys(self):
        engine = create_engine("sqlite:///:memory:")

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    def test_upgrade_adds_scheduling_fields_and_digest_relations(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_10(connection)
            migration = self.load_migration(
                "20261201_11_scheduled_alerts_and_operations.py",
            )
            self.apply_migration(connection, migration, "upgrade")

            tables = set(inspect(connection).get_table_names())
            self.assertIn("notification_delivery_settings", tables)
            self.assertIn("notification_digest_items", tables)
            notification_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "rental_interest_notifications",
                )
            }
            self.assertIn("digest_key", notification_columns)
            self.assertIn("digest_count", notification_columns)
            outbox_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "notification_outbox_events",
                )
            }
            self.assertIn("delivery_frequency", outbox_columns)
            connection.execute(
                text(
                    "INSERT INTO notification_delivery_settings "
                    "(user_id, timezone, saved_search_frequency, "
                    "quiet_hours_enabled) VALUES "
                    "(1, 'Africa/Johannesburg', 'daily', 0)",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
        engine.dispose()

    def test_empty_upgrade_has_a_reversible_downgrade(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_10(connection)
            migration = self.load_migration(
                "20261201_11_scheduled_alerts_and_operations.py",
            )
            self.apply_migration(connection, migration, "upgrade")
            self.apply_migration(connection, migration, "downgrade")

            tables = set(inspect(connection).get_table_names())
            self.assertNotIn("notification_delivery_settings", tables)
            self.assertNotIn("notification_digest_items", tables)
            outbox_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "notification_outbox_events",
                )
            }
            self.assertNotIn("delivery_frequency", outbox_columns)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
