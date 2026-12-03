import runpy
import unittest
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text


class NotificationWorkerMigrationTests(unittest.TestCase):
    @staticmethod
    def load_migration() -> dict[str, object]:
        path = (
            Path(__file__).resolve().parents[1]
            / "migrations"
            / "versions"
            / "20261201_08_notification_worker_heartbeat.py"
        )
        return runpy.run_path(str(path))

    @staticmethod
    def apply_migration(connection, migration, action: str) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            migration[action]()

    def test_upgrade_and_guarded_downgrade(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        migration = self.load_migration()
        with engine.begin() as connection:
            self.apply_migration(connection, migration, "upgrade")
            self.assertIn(
                "notification_worker_heartbeats",
                inspect(connection).get_table_names(),
            )
            connection.execute(
                text(
                    "INSERT INTO notification_worker_heartbeats "
                    "(worker_id, status) VALUES ('worker-1', 'running')",
                ),
            )
            with self.assertRaises(RuntimeError):
                self.apply_migration(connection, migration, "downgrade")
            connection.execute(
                text(
                    "DELETE FROM notification_worker_heartbeats "
                    "WHERE worker_id = 'worker-1'",
                ),
            )
            self.apply_migration(connection, migration, "downgrade")
            self.assertNotIn(
                "notification_worker_heartbeats",
                inspect(connection).get_table_names(),
            )
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
