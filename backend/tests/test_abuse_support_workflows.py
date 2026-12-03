import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.abuse_support import (
    admin_router as abuse_admin_router,
    support_router,
)
from app.db.base import Base
from app.db.session import get_db
from app.models.abuse_indicator import AbuseIndicator, AbuseIndicatorHistory
from app.models.listing import Listing
from app.models.contact_request import ContactRequest
from app.models.lead import Lead
from app.models.report import Report
from app.models.rental_interest import RentalInterest
from app.models.role import Role
from app.models.security_audit import SecurityAuditEvent
from app.models.support_case import SupportCase, SupportCaseHistory
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.support import (
    SupportCaseCreateRequest,
    SupportCaseUpdateRequest,
)
from app.services.abuse_indicator_service import AbuseIndicatorService
from app.services.abuse_monitoring_service import AbuseMonitoringService
from app.services.support_case_service import (
    SupportCaseForbiddenError,
    SupportCaseNotFoundError,
    SupportCaseRateLimitError,
    SupportCaseService,
    SupportCaseStateError,
)


class AbuseAndSupportWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.db.add_all(
            [
                User(
                    user_id=user_id,
                    full_name=f"User {user_id}",
                    phone_no=f"+2782000000{user_id}",
                    email=f"user{user_id}@example.test",
                )
                for user_id in (1, 2, 3)
            ],
        )
        self.db.add(Role(role_id=1, name="admin"))
        self.db.flush()
        self.db.add(UserRole(user_id=2, role_id=1))
        self.db.commit()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_repeated_reports_create_reviewable_indicator(self) -> None:
        now = datetime.now(timezone.utc)
        reports = [
            Report(
                report_id=report_id,
                target_user_id=3,
                tenant_id=1,
                reason="fake_account",
                created_at=now - timedelta(minutes=report_id),
            )
            for report_id in (1, 2)
        ]
        events = [
            SecurityAuditEvent(
                actor_user_id=1,
                actor_role="tenant",
                action_type="report.created",
                resource_type="report",
                resource_id=str(report.report_id),
                created_at=report.created_at,
            )
            for report in reports
        ]
        self.db.add_all([*reports, *events])
        self.db.flush()

        monitor = AbuseMonitoringService(self.db)
        monitor._settings = SimpleNamespace(
            abuse_repeated_reports_threshold=2,
            abuse_repeated_reports_window_minutes=60,
            abuse_admin_activity_threshold=30,
            abuse_admin_activity_window_minutes=15,
        )
        for event in events:
            monitor.evaluate_event(event)

        indicator = self.db.scalar(
            select(AbuseIndicator).where(
                AbuseIndicator.signal_type == "repeated_reports",
            ),
        )
        self.assertIsNotNone(indicator)
        self.assertEqual(indicator.subject_type, "user")
        self.assertEqual(indicator.subject_id, "3")
        self.assertEqual(indicator.observation_count, 2)
        self.assertEqual(indicator.status, "open")
        self.assertFalse(self.db.get(User, 3).is_suspended)

    def test_activity_patterns_cross_threshold_without_automatic_enforcement(
        self,
    ) -> None:
        now = datetime.now(timezone.utc)
        patterns = {
            "listing_activity": ("listing.created", "listing"),
            "failed_authentication": ("auth.login_failed", "user"),
            "frequent_enquiries": ("contact_request.created", "listing"),
            "duplicate_enquiries": (
                "contact_request.duplicate_attempt",
                "listing",
            ),
            "contact_sharing_attempts": (
                "conversation.contact_share_blocked",
                "conversation",
            ),
            "unusual_admin_activity": ("admin.account_reviewed", "user"),
        }
        events: list[SecurityAuditEvent] = []
        for signal_type, (action_type, resource_type) in patterns.items():
            actor_id = 2 if signal_type == "unusual_admin_activity" else 1
            actor_role = "admin" if actor_id == 2 else "tenant"
            for attempt in range(2):
                events.append(
                    SecurityAuditEvent(
                        actor_user_id=actor_id,
                        actor_role=actor_role,
                        action_type=action_type,
                        resource_type=resource_type,
                        resource_id=(
                            "14"
                            if resource_type == "listing"
                            else str(actor_id)
                            if resource_type == "user"
                            else "22"
                        ),
                        created_at=now - timedelta(minutes=attempt),
                    ),
                )
        self.db.add_all(events)
        self.db.flush()

        monitor = AbuseMonitoringService(self.db)
        monitor._settings = SimpleNamespace(
            abuse_listing_activity_threshold=2,
            abuse_listing_activity_window_minutes=60,
            abuse_failed_login_threshold=2,
            abuse_failed_login_window_minutes=60,
            abuse_frequent_enquiries_threshold=2,
            abuse_frequent_enquiries_window_minutes=60,
            abuse_duplicate_enquiries_threshold=2,
            abuse_duplicate_enquiries_window_minutes=60,
            abuse_contact_share_threshold=2,
            abuse_contact_share_window_minutes=60,
            abuse_admin_activity_threshold=2,
            abuse_admin_activity_window_minutes=60,
        )
        for event in events:
            monitor.evaluate_event(event)

        signals = set(
            self.db.scalars(
                select(AbuseIndicator.signal_type),
            ).all(),
        )
        self.assertEqual(signals, set(patterns))
        self.assertFalse(self.db.get(User, 1).is_suspended)
        self.assertFalse(self.db.get(User, 2).is_suspended)

    def test_false_positive_outcome_is_recorded_without_restricting_account(
        self,
    ) -> None:
        indicator = AbuseIndicator(
            signal_type="listing_activity",
            subject_type="user",
            subject_id="3",
            observation_count=2,
            threshold=2,
            window_minutes=60,
            window_start=datetime.now(timezone.utc),
        )
        self.db.add(indicator)
        self.db.flush()

        service = AbuseIndicatorService(self.db)
        note_history = service.add_note(
            indicator.indicator_id,
            actor_user_id=2,
            note="Reviewing the listing-creation pattern.",
        )
        self.assertEqual(note_history[-1].action, "note_added")
        result = service.update_status(
            indicator.indicator_id,
            actor_user_id=2,
            status="false_positive",
            note="Reviewed; activity was expected.",
        )

        self.assertEqual(result.status, "false_positive")
        self.assertEqual(
            result.resolution_note,
            "Reviewed; activity was expected.",
        )
        self.assertFalse(self.db.get(User, 3).is_suspended)
        history = self.db.scalars(
            select(AbuseIndicatorHistory).where(
                AbuseIndicatorHistory.indicator_id == indicator.indicator_id,
            ),
        ).all()
        self.assertEqual(len(history), 2)

    def test_support_case_owner_and_resolution_lifecycle(self) -> None:
        service = SupportCaseService(self.db)
        case = service.create(
            1,
            SupportCaseCreateRequest(
                category="verification_problem",
                subject="Phone verification help",
                details="I cannot complete phone verification.",
            ),
        )

        with self.assertRaises(SupportCaseNotFoundError):
            service.get_for_user(case.case_id, requester_user_id=3)

        with self.assertRaises(SupportCaseForbiddenError):
            service.assign(
                case.case_id,
                actor_user_id=2,
                assigned_admin_user_id=3,
                note="Assign to non-admin.",
            )

        assigned = service.assign(
            case.case_id,
            actor_user_id=2,
            assigned_admin_user_id=2,
            note="Taking ownership.",
        )
        self.assertEqual(assigned.assigned_admin_user_id, 2)
        history_after_note = service.add_internal_note(
            case.case_id,
            actor_user_id=2,
            note="Reviewing the account verification flow.",
        )
        self.assertEqual(history_after_note[-1].action, "note_added")

        with self.assertRaises(SupportCaseStateError):
            service.update(
                case.case_id,
                actor_user_id=2,
                request=SupportCaseUpdateRequest.model_construct(
                    status="resolved",
                ),
            )

        resolved = service.update(
            case.case_id,
            actor_user_id=2,
            request=SupportCaseUpdateRequest(
                status="resolved",
                note="Guided the user through the process.",
            ),
        )
        self.assertEqual(resolved.status, "resolved")
        self.assertIsNotNone(resolved.resolved_at)
        self.assertEqual(
            resolved.resolution_note,
            "Guided the user through the process.",
        )
        history = service.get_history(case.case_id)
        self.assertEqual(
            [entry.action for entry in history],
            ["created", "assigned", "note_added", "status_changed"],
        )
        audit_event = self.db.scalar(
            select(SecurityAuditEvent).where(
                SecurityAuditEvent.action_type == "support_case.created",
            ),
        )
        self.assertNotIn(
            "I cannot complete phone verification.",
            audit_event.reason or "",
        )
        self.assertIsNotNone(
            self.db.get(SupportCase, case.case_id),
        )
        self.assertEqual(
            self.db.scalar(
                select(SupportCaseHistory.case_id).where(
                    SupportCaseHistory.case_id == case.case_id,
                    SupportCaseHistory.action == "status_changed",
                ),
            ),
            case.case_id,
        )

    def test_support_submissions_obey_the_configured_daily_cap(self) -> None:
        service = SupportCaseService(self.db)
        request = SupportCaseCreateRequest(
            category="technical_support",
            subject="Technical issue",
            details="The application does not load correctly.",
        )
        with patch(
            "app.services.support_case_service.get_settings",
            return_value=SimpleNamespace(support_max_submissions_per_day=1),
        ):
            service.create(1, request)
            with self.assertRaises(SupportCaseRateLimitError):
                service.create(1, request)

    def test_support_and_abuse_admin_apis_reject_non_admin_users(self) -> None:
        app = FastAPI()
        app.include_router(abuse_admin_router, prefix="/api/v1")
        app.include_router(support_router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: self.db.get(User, 1)

        with TestClient(app) as client:
            abuse_response = client.get("/api/v1/admin/abuse-indicators")
            support_response = client.get("/api/v1/admin/support-cases")

        self.assertEqual(abuse_response.status_code, 403)
        self.assertEqual(support_response.status_code, 403)
