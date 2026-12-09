import unittest
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


class MigrationRevisionBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        backend = Path(__file__).resolve().parents[1]
        cls.script = ScriptDirectory.from_config(
            Config(str(backend / "alembic.ini")),
        )

    def test_revision_bridge_preserves_known_pre_vacancy_parent(self) -> None:
        bridge = self.script.get_revision("20261127_26")
        self.assertEqual(bridge.down_revision, "20261124_25")

    def test_merge_recognizes_the_deployed_revision_marker(self) -> None:
        bridge = self.script.get_revision("20261112_21")
        self.assertEqual(bridge.down_revision, "20261111_20")
        merge = self.script.get_revision("20261208_02")
        self.assertEqual(
            set(merge.down_revision),
            {"20261208_01", "20261112_21"},
        )

    def test_merge_joins_deployed_and_local_migration_heads(self) -> None:
        merge = self.script.get_revision("20261202_01")
        self.assertEqual(
            set(merge.down_revision),
            {"20261127_26", "20261201_11"},
        )
        self.assertEqual(self.script.get_heads(), ["20261209_02"])
        self.assertEqual(self.script.get_revision("20261209_02").down_revision, "20261209_01")
        self.assertEqual(self.script.get_revision("20261209_01").down_revision, "20261208_02")
        self.assertEqual(self.script.get_revision("20261208_01").down_revision, "20261207_02")
        audit = self.script.get_revision("20261202_05")
        self.assertEqual(audit.down_revision, "20261202_04")
        permissions = self.script.get_revision("20261202_04")
        self.assertEqual(permissions.down_revision, "20261202_03")
        reporting = self.script.get_revision("20261202_03")
        self.assertEqual(reporting.down_revision, "20261202_02")
        abuse_support = self.script.get_revision("20261202_06")
        self.assertEqual(abuse_support.down_revision, "20261202_05")
        marketplace_analytics = self.script.get_revision("20261203_01")
        self.assertEqual(marketplace_analytics.down_revision, "20261202_06")
        landlord_analytics_indexes = self.script.get_revision("20261203_02")
        self.assertEqual(landlord_analytics_indexes.down_revision, "20261203_01")
        tenant_journey_indexes = self.script.get_revision("20261203_03")
        self.assertEqual(tenant_journey_indexes.down_revision, "20261203_02")
        matching_execution_analytics = self.script.get_revision("20261203_04")
        self.assertEqual(matching_execution_analytics.down_revision, "20261203_03")
        inventory_foundation = self.script.get_revision("20261207_01")
        self.assertEqual(inventory_foundation.down_revision, "20261203_04")
        draft_batch = self.script.get_revision("20261207_02")
        self.assertEqual(draft_batch.down_revision, "20261207_01")


if __name__ == "__main__":
    unittest.main()
