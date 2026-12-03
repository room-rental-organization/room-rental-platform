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

    def test_deployed_revision_keeps_real_account_security_upgrade(self) -> None:
        revision = self.script.get_revision("20261127_26")
        self.assertEqual(Path(revision.path).name, "20261127_26_account_email_security.py")
        self.assertFalse((Path(revision.path).parent / "20261127_26_deployed_revision_bridge.py").exists())

    def test_merge_joins_deployed_and_local_migration_heads(self) -> None:
        merge = self.script.get_revision("20261202_01")
        self.assertEqual(
            set(merge.down_revision),
            {"20261127_26", "20261201_11"},
        )
        self.assertEqual(self.script.get_heads(), ["20261203_03"])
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


if __name__ == "__main__":
    unittest.main()
