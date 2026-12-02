import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError


class NotificationDeliveryMigrationTests(unittest.TestCase):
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
    def make_engine():
        engine = create_engine("sqlite:///:memory:")

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    @staticmethod
    def create_prerequisite_tables(connection) -> None:
        connection.execute(
            text("CREATE TABLE users (user_id INTEGER PRIMARY KEY)"),
        )
        connection.execute(
            text("CREATE TABLE listings (listing_id INTEGER PRIMARY KEY)"),
        )
        connection.execute(
            text(
                "CREATE TABLE rental_interests "
                "(interest_id INTEGER PRIMARY KEY)",
            ),
        )
        connection.execute(
            text("CREATE TABLE vacancies (vacancy_id INTEGER PRIMARY KEY)"),
        )
        connection.execute(
            text(
                "CREATE TABLE saved_searches ("
                "saved_search_id INTEGER PRIMARY KEY, "
                "alerts_enabled BOOLEAN NOT NULL DEFAULT 0, "
                "alerts_opted_in_at DATETIME)",
            ),
        )
        connection.execute(
            text(
                "CREATE TABLE tenant_rental_profiles "
                "(profile_id INTEGER PRIMARY KEY)",
            ),
        )
        connection.execute(text("INSERT INTO users VALUES (1)"))
        connection.execute(text("INSERT INTO listings VALUES (10)"))
        connection.execute(text("INSERT INTO rental_interests VALUES (20)"))
        connection.execute(text("INSERT INTO saved_searches VALUES (6, 0, NULL)"))
        connection.execute(text("INSERT INTO tenant_rental_profiles VALUES (5)"))

    @staticmethod
    def apply_migration(connection, migration: dict[str, object], action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def migrate_to_delivery_attempts(self, connection) -> dict[str, object]:
        self.create_prerequisite_tables(connection)
        self.apply_migration(
            connection,
            self.load_migration(
                "20261111_19_rental_interest_notifications.py",
            ),
            "upgrade",
        )
        self.apply_migration(
            connection,
            self.load_migration("20261201_05_notification_outbox.py"),
            "upgrade",
        )
        connection.execute(
            text(
                "INSERT INTO rental_interest_notifications "
                "(notification_id, recipient_user_id, interest_id, listing_id, "
                "event_key, event_type, title, body, whatsapp_delivery_status, "
                "created_at) VALUES "
                "(1, 1, 20, 10, 'legacy-key', 'interest_registered', "
                "'Interest received', 'Your interest was received.', "
                "'skipped', '2026-11-30 10:00:00')",
            ),
        )
        connection.execute(
            text(
                "INSERT INTO rental_interest_notifications "
                "(notification_id, recipient_user_id, interest_id, listing_id, "
                "event_key, event_type, title, body, whatsapp_delivery_status, "
                "whatsapp_next_attempt_at, created_at) VALUES "
                "(2, 1, 20, 10, 'pending-key', 'interest_status_updated', "
                "'Interest updated', 'Status changed.', 'pending', "
                "'2026-12-02 10:00:00', '2026-11-30 10:00:00')",
            ),
        )
        connection.execute(
            text(
                "INSERT INTO rental_interest_notifications "
                "(notification_id, recipient_user_id, interest_id, listing_id, "
                "event_key, event_type, title, body, whatsapp_delivery_status, "
                "whatsapp_started_at, created_at) VALUES "
                "(3, 1, 20, 10, 'processing-key', 'interest_status_updated', "
                "'Interest updated', 'Status changed.', 'sending', "
                "'2026-11-30 10:01:00', '2026-11-30 10:00:00')",
            ),
        )
        migration = self.load_migration(
            "20261201_06_notification_delivery_attempts.py",
        )
        self.apply_migration(connection, migration, "upgrade")
        return migration

    def test_upgrade_backfills_status_and_adds_delivery_attempt_constraints(
        self,
    ) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            self.migrate_to_delivery_attempts(connection)

            notification = connection.execute(
                text(
                    "SELECT notification_type, status, scheduled_at, "
                    "processing_at, tenant_profile_id, saved_search_id "
                    "FROM rental_interest_notifications WHERE notification_id = 1",
                ),
            ).one()
            self.assertEqual(notification[0], "rental_interest")
            self.assertEqual(notification[1], "sent")
            self.assertEqual(notification[2], "2026-11-30 10:00:00")
            self.assertIsNone(notification[3])
            self.assertIsNone(notification[4])
            self.assertIsNone(notification[5])
            migrated_states = connection.execute(
                text(
                    "SELECT notification_id, status, scheduled_at, processing_at "
                    "FROM rental_interest_notifications "
                    "WHERE notification_id IN (2, 3) ORDER BY notification_id",
                ),
            ).all()
            self.assertEqual(
                migrated_states,
                [
                    (
                        2,
                        "pending",
                        "2026-12-02 10:00:00",
                        None,
                    ),
                    (
                        3,
                        "processing",
                        "2026-11-30 10:00:00",
                        "2026-11-30 10:01:00",
                    ),
                ],
            )
            self.assertIn(
                "notification_delivery_attempts",
                inspect(connection).get_table_names(),
            )

            connection.execute(
                text(
                    "INSERT INTO notification_delivery_attempts "
                    "(delivery_attempt_id, notification_id, channel, "
                    "attempt_number, outcome, provider_reference) VALUES "
                    "(1, 1, 'whatsapp', 1, 'success', 'provider-ref')",
                ),
            )
            attempt = connection.execute(
                text(
                    "SELECT outcome, provider_reference "
                    "FROM notification_delivery_attempts "
                    "WHERE delivery_attempt_id = 1",
                ),
            ).one()
            self.assertEqual(attempt, ("success", "provider-ref"))

            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_delivery_attempts "
                        "(delivery_attempt_id, notification_id, channel, "
                        "attempt_number) VALUES (2, 1, 'whatsapp', 1)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO rental_interest_notifications "
                        "(notification_id, recipient_user_id, interest_id, "
                        "listing_id, event_key, event_type, title, body) VALUES "
                        "(4, 1, 20, 10, 'legacy-key', 'interest_registered', "
                        "'Duplicate', 'Duplicate event key.')",
                    ),
                )
        engine.dispose()

    def test_notification_foreign_keys_and_preferences_are_generalized(
        self,
    ) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            self.migrate_to_delivery_attempts(connection)
            connection.execute(
                text(
                    "INSERT INTO notification_preferences "
                    "(preference_id, user_id, event_category, channel) "
                    "VALUES (1, 1, 'saved_search_match', 'in_app')",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO rental_interest_notifications "
                    "(notification_id, recipient_user_id, interest_id, "
                    "listing_id, event_key, event_type, notification_type, "
                    "title, body, tenant_profile_id, saved_search_id) VALUES "
                    "(4, 1, 20, 10, 'related-key', 'vacancy_match', "
                    "'vacancy_match', 'A match', 'A vacancy may match.', "
                    "5, 6)",
                ),
            )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_delivery_attempts "
                        "(delivery_attempt_id, notification_id, channel, "
                        "attempt_number) VALUES (3, 999, 'whatsapp', 1)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO rental_interest_notifications "
                        "(notification_id, recipient_user_id, interest_id, "
                        "listing_id, event_key, event_type, title, body, "
                        "tenant_profile_id, saved_search_id) VALUES "
                        "(5, 1, 20, 10, 'invalid-profile', "
                        "'vacancy_match', 'Invalid', 'Missing profile.', "
                        "999, 6)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO rental_interest_notifications "
                        "(notification_id, recipient_user_id, interest_id, "
                        "listing_id, event_key, event_type, title, body, "
                        "tenant_profile_id, saved_search_id) VALUES "
                        "(6, 1, 20, 10, 'invalid-search', "
                        "'vacancy_match', 'Invalid', 'Missing search.', "
                        "5, 999)",
                    ),
                )
        engine.dispose()

    def test_downgrade_refuses_to_delete_attempt_history(self) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            migration = self.migrate_to_delivery_attempts(connection)
            connection.execute(
                text(
                    "INSERT INTO notification_delivery_attempts "
                    "(delivery_attempt_id, notification_id, channel, "
                    "attempt_number) VALUES (1, 1, 'in_app', 1)",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertEqual(
                connection.execute(
                    text("SELECT count(*) FROM notification_delivery_attempts"),
                ).scalar_one(),
                1,
            )
        engine.dispose()

    def test_downgrade_refuses_to_remove_generalized_preferences(self) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            migration = self.migrate_to_delivery_attempts(connection)
            connection.execute(
                text(
                    "INSERT INTO notification_preferences "
                    "(preference_id, user_id, event_category, channel) "
                    "VALUES (1, 1, 'saved_search_match', 'whatsapp')",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertIn(
                "notification_delivery_attempts",
                inspect(connection).get_table_names(),
            )
        engine.dispose()

    def test_downgrade_removes_schema_when_no_new_data_exists(self) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            migration = self.migrate_to_delivery_attempts(connection)
            self.apply_migration(connection, migration, "downgrade")
            tables = set(inspect(connection).get_table_names())
            self.assertNotIn("notification_delivery_attempts", tables)
            columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "rental_interest_notifications",
                )
            }
            self.assertNotIn("notification_type", columns)
            self.assertNotIn("scheduled_at", columns)
            self.assertNotIn("tenant_profile_id", columns)
            preference_checks = inspect(connection).get_check_constraints(
                "notification_preferences",
            )
            self.assertIn(
                "notification_preferences_category_check",
                {check["name"] for check in preference_checks},
            )
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
