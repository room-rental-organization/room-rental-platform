import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError


class NotificationDomainEventMigrationTests(unittest.TestCase):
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
    def apply_migration(connection, migration: dict[str, object], action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def migrate_to_06(self, connection) -> None:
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
        connection.execute(
            text("CREATE TABLE vacancy_events (event_id INTEGER PRIMARY KEY)"),
        )
        connection.execute(
            text(
                "CREATE TABLE contact_request_history "
                "(history_id INTEGER PRIMARY KEY)",
            ),
        )
        connection.execute(
            text(
                "CREATE TABLE lead_stage_history "
                "(history_id INTEGER PRIMARY KEY)",
            ),
        )
        connection.execute(text("INSERT INTO users VALUES (1)"))
        connection.execute(text("INSERT INTO listings VALUES (10)"))
        connection.execute(text("INSERT INTO rental_interests VALUES (20)"))
        connection.execute(text("INSERT INTO vacancies VALUES (30)"))
        connection.execute(
            text("INSERT INTO saved_searches VALUES (6, 0, NULL)"),
        )
        connection.execute(
            text("INSERT INTO tenant_rental_profiles VALUES (5)"),
        )
        connection.execute(text("INSERT INTO vacancy_events VALUES (70)"))
        connection.execute(
            text("INSERT INTO contact_request_history VALUES (80)"),
        )
        connection.execute(
            text("INSERT INTO lead_stage_history VALUES (90)"),
        )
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
        self.apply_migration(
            connection,
            self.load_migration("20261201_06_notification_delivery_attempts.py"),
            "upgrade",
        )

    def test_upgrade_allows_domain_event_sources_and_enforces_references(
        self,
    ) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            self.migrate_to_06(connection)
            migration = self.load_migration(
                "20261201_07_notification_domain_events.py",
            )
            self.apply_migration(connection, migration, "upgrade")

            columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "notification_outbox_events",
                )
            }
            self.assertTrue(
                {
                    "vacancy_event_id",
                    "tenant_profile_id",
                    "saved_search_id",
                    "contact_request_history_id",
                    "lead_history_id",
                }.issubset(columns),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, vacancy_id, "
                    "vacancy_event_id) VALUES "
                    "(1, 'vacancy-opened-1', 'vacancy_available', 30, 70)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, tenant_profile_id) "
                    "VALUES (2, 'tenant-ready-1', 'tenant_ready_to_move', 5)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, vacancy_id, "
                    "vacancy_event_id, saved_search_id) VALUES "
                    "(3, 'saved-search-1', 'saved_search_match', 30, 70, 6)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, "
                    "contact_request_history_id) VALUES "
                    "(4, 'enquiry-1', 'enquiry_updated', 80)",
                ),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_outbox_events "
                    "(outbox_event_id, event_key, event_type, lead_history_id) "
                    "VALUES (5, 'viewing-1', 'viewing_updated', 90)",
                ),
            )

            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_outbox_events "
                        "(event_key, event_type, tenant_profile_id) "
                        "VALUES ('invalid-profile', 'tenant_ready_to_move', 999)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_outbox_events "
                        "(event_key, event_type, vacancy_id) "
                        "VALUES ('invalid-source', 'tenant_ready_to_move', 30)",
                    ),
                )
            with self.assertRaises(IntegrityError):
                connection.execute(
                    text(
                        "INSERT INTO notification_outbox_events "
                        "(event_key, event_type, tenant_profile_id) "
                        "VALUES ('tenant-ready-1', 'tenant_ready_to_move', 5)",
                    ),
                )

            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            self.assertEqual(
                connection.execute(
                    text("SELECT count(*) FROM notification_outbox_events"),
                ).scalar_one(),
                5,
            )
        engine.dispose()

    def test_downgrade_succeeds_when_no_new_event_data_exists(self) -> None:
        engine = self.make_engine()
        with engine.begin() as connection:
            self.migrate_to_06(connection)
            migration = self.load_migration(
                "20261201_07_notification_domain_events.py",
            )
            self.apply_migration(connection, migration, "upgrade")
            self.apply_migration(connection, migration, "downgrade")

            columns = {
                column["name"]
                for column in inspect(connection).get_columns(
                    "notification_outbox_events",
                )
            }
            self.assertNotIn("tenant_profile_id", columns)
            self.assertNotIn("saved_search_id", columns)
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
