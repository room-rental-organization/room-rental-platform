import unittest

from sqlalchemy import create_engine, delete, update
from sqlalchemy.orm import Session

from app.core.request_context import get_request_id, reset_request_id, set_request_id
from app.db.base import Base
from app.models.security_audit import SecurityAuditEvent
from app.models.user import User
from app.services.security_audit_service import (
    record_security_audit,
    sanitize_audit_reason,
)


class SecurityAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(
            self.engine,
            tables=[User.__table__, SecurityAuditEvent.__table__],
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_audit_records_cannot_be_updated_or_deleted_through_orm(self) -> None:
        with Session(self.engine) as session:
            event = SecurityAuditEvent(
                actor_role="admin",
                action_type="account.restricted",
                resource_type="user",
                resource_id="42",
            )
            session.add(event)
            session.commit()

            event.action_type = "account.restored"
            with self.assertRaisesRegex(ValueError, "append-only"):
                session.commit()
            session.rollback()

            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(delete(SecurityAuditEvent))

            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(
                    update(SecurityAuditEvent).values(action_type="changed"),
                )

    def test_audit_reason_redacts_tokens_and_personal_identifiers(self) -> None:
        reason = sanitize_audit_reason(
            "Email private@example.com, phone +27123456789, "
            "token eyJabcdefghijk.abcdefghijk.abcdefghijk",
        )

        self.assertNotIn("private@example.com", reason)
        self.assertNotIn("+27123456789", reason)
        self.assertNotIn("eyJabcdefghijk", reason)
        self.assertIn("[redacted email]", reason)
        self.assertIn("[redacted number]", reason)
        self.assertIn("[redacted token]", reason)

    def test_recorded_event_carries_current_request_correlation_id(self) -> None:
        token = set_request_id("request-123")
        try:
            with Session(self.engine) as session:
                event = record_security_audit(
                    session,
                    actor_user_id=None,
                    actor_role="system",
                    action_type="verification.expired",
                    resource_type="verification",
                    resource_id=7,
                )

            self.assertEqual(event.request_id, "request-123")
        finally:
            reset_request_id(token)
        self.assertIsNone(get_request_id())
