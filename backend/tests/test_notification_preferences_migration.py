import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError


class NotificationPreferencesMigrationTests(unittest.TestCase):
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
    def create_engine_with_foreign_keys():
        engine = create_engine("sqlite:///:memory:")

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    @staticmethod
    def apply_migration(connection, migration, action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def migrate_to_09(self, connection) -> None:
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
        ):
            self.apply_migration(
                connection,
                self.load_migration(name),
                "upgrade",
            )

    def test_upgrade_expands_categories_and_creates_consent_history(
        self,
    ) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_09(connection)
            migration = self.load_migration(
                "20261201_10_user_notification_preferences.py",
            )
            self.apply_migration(connection, migration, "upgrade")

            table_names = set(inspect(connection).get_table_names())
            self.assertIn("notification_preference_changes", table_names)
            self.assertIn(
                "notification_preference_changes_user_changed_idx",
                {
                    index["name"]
                    for index in inspect(connection).get_indexes(
                        "notification_preference_changes",
                    )
                },
            )
            self.assertIn(
                "notification_preference_changes_search_changed_idx",
                {
                    index["name"]
                    for index in inspect(connection).get_indexes(
                        "notification_preference_changes",
                    )
                },
            )
            connection.execute(
                text(
                    "INSERT INTO saved_searches "
                    "(saved_search_id, alerts_enabled) VALUES (51, 1)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_preferences "
                    "(preference_id, user_id, event_category, channel, "
                    "enabled, consented_at) VALUES "
                    "(10, 1, 'saved_search', 'in_app', 0, NULL)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_preference_changes "
                    "(change_id, user_id, event_category, channel, enabled, "
                    "consent_action, saved_search_id, changed_at) VALUES "
                    "(11, 1, 'saved_search', 'whatsapp', 1, 'granted', "
                    "51, '2026-12-01 10:00:00')",
                ),
            )
            connection.execute(
                text("DELETE FROM saved_searches WHERE saved_search_id = 51"),
            )
            self.assertIsNone(
                connection.execute(
                    text(
                        "SELECT saved_search_id "
                        "FROM notification_preference_changes "
                        "WHERE change_id = 11",
                    ),
                ).scalar_one(),
            )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_preferences "
                        "(preference_id, user_id, event_category, channel, "
                        "enabled, consented_at) VALUES "
                        "(12, 1, 'marketing', 'in_app', 0, NULL)",
                    ),
                )
        engine.dispose()

    def test_downgrade_refuses_to_delete_preference_audit(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_09(connection)
            migration = self.load_migration(
                "20261201_10_user_notification_preferences.py",
            )
            self.apply_migration(connection, migration, "upgrade")
            connection.execute(
                text(
                    "INSERT INTO notification_preference_changes "
                    "(change_id, user_id, event_category, channel, enabled, "
                    "consent_action, changed_at) VALUES "
                    "(11, 1, 'enquiry_updates', 'in_app', 0, 'withdrawn', "
                    "'2026-12-01 10:00:00')",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertEqual(
                connection.execute(
                    text(
                        "SELECT count(*) FROM notification_preference_changes",
                    ),
                ).scalar_one(),
                1,
            )
        engine.dispose()

    def test_empty_upgrade_can_be_downgraded(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_09(connection)
            migration = self.load_migration(
                "20261201_10_user_notification_preferences.py",
            )
            self.apply_migration(connection, migration, "upgrade")
            self.apply_migration(connection, migration, "downgrade")
            self.assertNotIn(
                "notification_preference_changes",
                inspect(connection).get_table_names(),
            )
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
