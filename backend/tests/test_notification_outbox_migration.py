import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text


class NotificationOutboxMigrationTests(unittest.TestCase):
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
        connection.execute(text("INSERT INTO users VALUES (1)"))
        connection.execute(text("INSERT INTO listings VALUES (10)"))
        connection.execute(text("INSERT INTO rental_interests VALUES (20)"))
        connection.execute(text("INSERT INTO vacancies VALUES (30)"))

    @staticmethod
    def apply_migration(connection, migration: dict[str, object], action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def test_upgrade_preserves_interest_notifications_and_adds_outbox(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        old_migration = self.load_migration(
            "20261111_19_rental_interest_notifications.py",
        )
        migration = self.load_migration("20261201_05_notification_outbox.py")

        with engine.begin() as connection:
            self.create_prerequisite_tables(connection)
            self.apply_migration(connection, old_migration, "upgrade")
            connection.execute(
                text(
                    "INSERT INTO rental_interest_notifications "
                    "(notification_id, recipient_user_id, interest_id, "
                    "listing_id, event_key, event_type, title, body, "
                    "whatsapp_delivery_status) VALUES "
                    "(1, 1, 20, 10, 'legacy-key', 'interest_registered', "
                    "'Interest received', 'We received your interest.', "
                    "'skipped')",
                ),
            )

            self.apply_migration(connection, migration, "upgrade")

            existing = connection.execute(
                text(
                    "SELECT interest_id, listing_id, whatsapp_attempts "
                    "FROM rental_interest_notifications "
                    "WHERE notification_id = 1",
                ),
            ).one()
            self.assertEqual(existing, (20, 10, 0))
            inspector = inspect(connection)
            self.assertIn(
                "notification_outbox_events",
                inspector.get_table_names(),
            )
            self.assertIn(
                "notification_preferences",
                inspector.get_table_names(),
            )
            self.assertIn(
                "rental_interest_notifications_whatsapp_due_idx",
                {
                    index["name"]
                    for index in inspector.get_indexes(
                        "rental_interest_notifications",
                    )
                },
            )

            connection.execute(
                text(
                    "INSERT INTO rental_interest_notifications "
                    "(notification_id, recipient_user_id, interest_id, listing_id, vacancy_id, "
                    "event_key, event_type, title, body, "
                    "whatsapp_delivery_status) VALUES "
                    "(2, 1, NULL, 10, 30, 'vacancy-event', 'vacancy_match', "
                    "'A vacancy may match', 'A room is available.', "
                    "'skipped')",
                ),
            )

            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertIn(
                "notification_outbox_events",
                inspect(connection).get_table_names(),
            )

        engine.dispose()

    def test_downgrade_removes_new_schema_when_only_legacy_rows_exist(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        old_migration = self.load_migration(
            "20261111_19_rental_interest_notifications.py",
        )
        migration = self.load_migration("20261201_05_notification_outbox.py")

        with engine.begin() as connection:
            self.create_prerequisite_tables(connection)
            self.apply_migration(connection, old_migration, "upgrade")
            self.apply_migration(connection, migration, "upgrade")
            self.apply_migration(connection, migration, "downgrade")

            tables = set(inspect(connection).get_table_names())
            self.assertNotIn("notification_outbox_events", tables)
            self.assertNotIn("notification_preferences", tables)
            notification_columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "rental_interest_notifications",
                )
            }
            self.assertNotIn("vacancy_id", notification_columns)
            self.assertIn("interest_id", notification_columns)

        engine.dispose()

    def test_downgrade_preserves_pending_events_and_explicit_preferences(
        self,
    ) -> None:
        engine = create_engine("sqlite:///:memory:")
        old_migration = self.load_migration(
            "20261111_19_rental_interest_notifications.py",
        )
        migration = self.load_migration("20261201_05_notification_outbox.py")

        with engine.begin() as connection:
            self.create_prerequisite_tables(connection)
            self.apply_migration(connection, old_migration, "upgrade")
            self.apply_migration(connection, migration, "upgrade")
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, vacancy_id) "
                    "VALUES (1, 'vacancy-event', 'vacancy_available', 30)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_preferences "
                    "(preference_id, user_id, event_category, channel, enabled, "
                    "consented_at) VALUES "
                    "(1, 1, 'vacancy_match', 'whatsapp', 1, "
                    "'2026-12-01 10:00:00')",
                ),
            )

            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertEqual(
                connection.execute(
                    text("SELECT count(*) FROM notification_outbox_events"),
                ).scalar_one(),
                1,
            )
            self.assertEqual(
                connection.execute(
                    text("SELECT count(*) FROM notification_preferences"),
                ).scalar_one(),
                1,
            )

        engine.dispose()


if __name__ == "__main__":
    unittest.main()
