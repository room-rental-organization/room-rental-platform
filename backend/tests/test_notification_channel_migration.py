import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError


class NotificationChannelMigrationTests(unittest.TestCase):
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

    def migrate_to_08(self, connection) -> None:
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

        migrations = (
            "20261111_19_rental_interest_notifications.py",
            "20261201_05_notification_outbox.py",
            "20261201_06_notification_delivery_attempts.py",
            "20261201_08_notification_worker_heartbeat.py",
        )
        for name in migrations:
            self.apply_migration(
                connection,
                self.load_migration(name),
                "upgrade",
            )

    def test_upgrade_adds_links_and_provider_receipt_fields(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_08(connection)
            migration = self.load_migration(
                "20261201_09_notification_delivery_channels.py",
            )
            self.apply_migration(connection, migration, "upgrade")

            notification_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "rental_interest_notifications",
                )
            }
            attempt_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "notification_delivery_attempts",
                )
            }
            self.assertTrue(
                {"contact_request_id", "lead_id"}.issubset(
                    notification_columns,
                ),
            )
            self.assertTrue(
                {"provider_status", "provider_status_at"}.issubset(
                    attempt_columns,
                ),
            )
            self.assertIn(
                "rental_interest_notifications_contact_request_idx",
                {index["name"] for index in inspect(connection).get_indexes(
                    "rental_interest_notifications",
                )},
            )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO rental_interest_notifications "
                        "(notification_id, recipient_user_id, event_key, "
                        "event_type, notification_type, title, body, status, "
                        "scheduled_at, whatsapp_delivery_status, created_at, "
                        "contact_request_id) VALUES "
                        "(1, 1, 'invalid-enquiry', 'enquiry_updated', "
                        "'general', 'Update', 'An update.', 'sent', "
                        "'2026-12-01 10:00:00', 'skipped', "
                        "'2026-12-01 10:00:00', 999)",
                    ),
                )
        engine.dispose()

    def test_downgrade_refuses_to_discard_channel_history(self) -> None:
        engine = self.create_engine_with_foreign_keys()
        with engine.begin() as connection:
            self.migrate_to_08(connection)
            migration = self.load_migration(
                "20261201_09_notification_delivery_channels.py",
            )
            self.apply_migration(connection, migration, "upgrade")
            connection.execute(
                text(
                    "INSERT INTO rental_interest_notifications "
                    "(notification_id, recipient_user_id, event_key, "
                    "event_type, notification_type, title, body, status, "
                    "scheduled_at, whatsapp_delivery_status, created_at, "
                    "contact_request_id) VALUES "
                    "(1, 1, 'enquiry-1', 'enquiry_updated', 'general', "
                    "'Enquiry updated', 'Your enquiry changed.', 'sent', "
                    "'2026-12-01 10:00:00', 'skipped', "
                    "'2026-12-01 10:00:00', 41)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_delivery_attempts "
                    "(delivery_attempt_id, notification_id, channel, "
                    "attempt_number, outcome, provider_reference, "
                    "provider_status) VALUES "
                    "(1, 1, 'whatsapp', 1, 'success', "
                    "'wamid.receipt', 'delivered')",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertEqual(
                connection.execute(
                    text(
                        "SELECT count(*) FROM notification_delivery_attempts",
                    ),
                ).scalar_one(),
                1,
            )
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
