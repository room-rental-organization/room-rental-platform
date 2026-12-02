import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from app.models.account_moderation import AccountModerationHistory
from app.models.role import Role
from app.models.security_audit import SecurityAuditEvent
from app.models.user import User
from app.services.account_moderation_service import (
    AccountModerationService,
    AccountModerationStateError,
)


class AccountModerationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        monitor_patch = patch(
            "app.services.abuse_monitoring_service.AbuseMonitoringService.evaluate_event",
        )
        monitor_patch.start()
        self.addCleanup(monitor_patch.stop)
        self.service = AccountModerationService(self.db)
        self.users = Mock()
        self.roles = Mock()
        self.service._users = self.users
        self.service._roles = self.roles
        self.user = User(
            user_id=7,
            full_name="Tenant",
            phone_no="+27820000007",
            email="tenant@example.test",
        )
        self.user.is_suspended = False
        self.users.get_by_id.return_value = self.user
        self.roles.list_for_user.return_value = [Role(role_id=1, name="tenant")]

    def test_restriction_and_restoration_are_audited(self) -> None:
        self.db.add.side_effect = lambda history: setattr(
            history,
            "created_at",
            datetime(2026, 12, 2, tzinfo=timezone.utc),
        )

        restricted = self.service.restrict(7, 4, "Repeated payment scam reports.")

        self.assertTrue(restricted.is_suspended)
        self.assertEqual(restricted.action, "restricted")
        stored_records = [
            call.args[0] for call in self.db.add.call_args_list
        ]
        history = next(
            record
            for record in stored_records
            if isinstance(record, AccountModerationHistory)
        )
        audit_event = next(
            record
            for record in stored_records
            if isinstance(record, SecurityAuditEvent)
        )
        self.assertEqual(history.actor_user_id, 4)
        self.assertEqual(history.reason, "Repeated payment scam reports.")
        self.assertEqual(
            audit_event.reason,
            "Account moderation reason is retained in moderation history.",
        )
        self.db.commit.assert_called_once()

        self.db.reset_mock()
        restored = self.service.restore(7, 4, "Investigation is complete.")
        self.assertFalse(restored.is_suspended)
        self.assertEqual(restored.action, "restored")
        self.db.commit.assert_called_once()

    def test_administrator_accounts_cannot_be_restricted(self) -> None:
        self.roles.list_for_user.return_value = [Role(role_id=1, name="admin")]

        with self.assertRaises(AccountModerationStateError):
            self.service.restrict(7, 4, "Investigation reason.")

        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_administrator_cannot_restrict_themselves(self) -> None:
        with self.assertRaises(AccountModerationStateError):
            self.service.restrict(4, 4, "Investigation reason.")

        self.users.get_by_id.assert_not_called()


if __name__ == "__main__":
    unittest.main()
