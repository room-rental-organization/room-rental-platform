import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.listing import Listing
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.notification_digest_item import NotificationDigestItem
from app.models.notification_delivery_settings import (
    NotificationDeliverySettings,
)
from app.models.notification_preference import NotificationPreference
from app.models.rental_interest_notification import (
    RentalInterestNotification,
)
from app.models.saved_search import SavedSearch
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.vacancy import VacancyLifecycleEvent
from app.services.notification_outbox_service import NotificationOutboxService


class NotificationOutboxServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Mock()
        self.db.scalars.return_value.all.return_value = []
        self.service = NotificationOutboxService(self.db)

    def test_vacancy_lifecycle_events_are_mapped_to_alert_events(self) -> None:
        opened = SimpleNamespace(
            event_id=14,
            vacancy_id=20,
            event_type="opened",
            new_status="open",
        )
        paused = SimpleNamespace(
            event_id=15,
            vacancy_id=20,
            event_type="paused",
            new_status="paused",
        )
        created = SimpleNamespace(
            event_id=16,
            vacancy_id=21,
            event_type="created",
            new_status="upcoming",
        )

        self.service.enqueue_vacancy_lifecycle_event(opened)
        self.service.enqueue_vacancy_lifecycle_event(paused)
        self.service.enqueue_vacancy_lifecycle_event(created)

        available, closed = [
            call.args[0] for call in self.db.add.call_args_list
        ]
        self.assertIsInstance(available, NotificationOutboxEvent)
        self.assertEqual(available.event_type, "vacancy_available")
        self.assertEqual(available.event_key, "vacancy-lifecycle:14")
        self.assertEqual(closed.event_type, "vacancy_closed")
        self.assertEqual(closed.vacancy_id, 20)
        self.assertEqual(self.db.add.call_count, 2)

    def test_filled_vacancy_creates_processable_filled_event(self) -> None:
        event = SimpleNamespace(
            event_id=29,
            vacancy_id=20,
            event_type="filled",
            new_status="filled",
        )

        self.service.enqueue_vacancy_lifecycle_event(event)

        filled = self.db.add.call_args.args[0]
        self.assertEqual(filled.event_type, "vacancy_filled")
        self.assertEqual(filled.event_key, "vacancy-filled:29")
        self.assertEqual(self.db.add.call_count, 1)

    def test_only_material_vacancy_changes_generate_update_events(self) -> None:
        expiry_only = SimpleNamespace(
            event_id=30,
            vacancy_id=20,
            event_type="updated",
            new_status="open",
            event_metadata={"changed_fields": ["expires_at"]},
        )
        rent_change = SimpleNamespace(
            event_id=31,
            vacancy_id=20,
            event_type="updated",
            new_status="open",
            event_metadata={"changed_fields": ["monthly_rent"]},
        )

        self.service.enqueue_vacancy_lifecycle_event(expiry_only)
        self.db.add.assert_not_called()

        self.service.enqueue_vacancy_lifecycle_event(rent_change)

        update_event = self.db.add.call_args.args[0]
        self.assertEqual(update_event.event_type, "vacancy_updated")
        self.assertEqual(update_event.event_key, "vacancy-lifecycle:31")

    def test_ready_to_move_event_requires_current_explicit_consent(self) -> None:
        inactive = SimpleNamespace(
            profile_id=5,
            participation_status="inactive",
            consent_version="v1",
            consented_at=datetime(2026, 12, 1),
        )
        active = TenantRentalProfile(
            profile_id=5,
            participation_status="active",
            consent_version="v1",
            consented_at=datetime(2026, 12, 1),
            updated_at=datetime(2026, 12, 2),
        )

        self.service.enqueue_tenant_ready_to_move(inactive)
        self.db.add.assert_not_called()

        self.service.enqueue_tenant_ready_to_move(active)

        event = self.db.add.call_args.args[0]
        self.assertEqual(event.event_type, "tenant_ready_to_move")
        self.assertEqual(event.tenant_profile_id, 5)
        self.assertEqual(event.event_key, "tenant-ready:5:2026-12-02T00:00:00")

    def test_vacancy_open_enqueues_opted_in_saved_search_match(self) -> None:
        event = VacancyLifecycleEvent(
            event_id=14,
            vacancy_id=20,
            event_type="opened",
            occurred_at=datetime(2026, 12, 1),
        )
        vacancy = SimpleNamespace(
            vacancy_id=20,
            listing_id=12,
            status="open",
        )
        listing = SimpleNamespace(
            listing_id=12,
            status="active",
            availability_status="available",
        )
        self.db.get.return_value = vacancy
        self.db.scalar.return_value = "approved"
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = listing
        self.service._saved_searches = Mock()
        self.service._saved_searches.matching_search_ids_for_vacancy.return_value = [
            9,
        ]
        self.db.scalars.return_value.all.side_effect = [
            [SavedSearch(saved_search_id=9, tenant_id=6)],
            [],
        ]

        self.service._enqueue_saved_search_match_events(event)

        saved_search_event = self.db.add.call_args.args[0]
        self.assertEqual(saved_search_event.event_type, "saved_search_match")
        self.assertEqual(
            saved_search_event.event_key,
            "saved-search-match:14:9",
        )
        self.assertEqual(saved_search_event.vacancy_id, 20)
        self.assertEqual(saved_search_event.vacancy_event_id, 14)
        self.assertEqual(saved_search_event.saved_search_id, 9)

    def test_vacancy_saved_search_event_is_scheduled_in_user_timezone(
        self,
    ) -> None:
        event = VacancyLifecycleEvent(
            event_id=14,
            vacancy_id=20,
            event_type="opened",
            occurred_at=datetime(2026, 12, 1, 11),
        )
        self.db.get.return_value = SimpleNamespace(
            vacancy_id=20,
            listing_id=12,
            status="open",
        )
        self.db.scalar.return_value = "approved"
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = SimpleNamespace(
            listing_id=12,
            status="active",
            availability_status="available",
        )
        self.service._saved_searches = Mock()
        self.service._saved_searches.matching_search_ids_for_vacancy.return_value = [
            9,
        ]
        self.db.scalars.return_value.all.side_effect = [
            [SavedSearch(saved_search_id=9, tenant_id=6)],
            [
                NotificationDeliverySettings(
                    user_id=6,
                    timezone="Africa/Johannesburg",
                    saved_search_frequency="daily",
                    quiet_hours_enabled=False,
                ),
            ],
        ]

        self.service._enqueue_saved_search_match_events(event)

        saved_search_event = self.db.add.call_args.args[0]
        self.assertEqual(saved_search_event.delivery_frequency, "daily")
        self.assertEqual(
            saved_search_event.available_at,
            datetime(2026, 12, 2, 7),
        )

    def test_worker_claim_filter_includes_supported_domain_events(self) -> None:
        self.db.scalar.return_value = None

        self.service.process_pending_events()

        statement = str(
            self.db.scalar.call_args.args[0].compile(
                compile_kwargs={"literal_binds": True},
            ),
        )
        self.assertIn("event_type IN", statement)
        self.assertIn("vacancy_closed", statement)
        self.assertIn("vacancy_filled", statement)
        self.assertIn("enquiry_updated", statement)
        self.assertIn("viewing_updated", statement)
        self.assertIn("tenant_ready_to_move", statement)
        self.assertIn("saved_search_match", statement)

    def test_disabled_saved_search_match_is_not_dispatched(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=55,
            event_key="saved-search-match:55:9",
            event_type="saved_search_match",
            vacancy_id=20,
            saved_search_id=9,
        )
        self.db.get.side_effect = [
            SavedSearch(
                saved_search_id=9,
                tenant_id=6,
                alerts_enabled=False,
                alerts_opted_in_at=datetime(2026, 12, 1, 8),
            ),
            SimpleNamespace(vacancy_id=20, status="open"),
        ]

        self.service._dispatch_saved_search_match(event)

        self.db.add.assert_not_called()
        self.db.add_all.assert_not_called()

    def test_filled_vacancy_event_closes_alerts_without_new_alerts(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=56,
            event_key="vacancy-filled:29",
            event_type="vacancy_filled",
            vacancy_id=20,
            status="processing",
        )
        self.db.get.return_value = event
        self.service._cancel_pending_vacancy_alerts = Mock()

        self.service._dispatch(event.outbox_event_id)

        self.service._cancel_pending_vacancy_alerts.assert_called_once_with(
            event,
        )
        self.db.add.assert_not_called()
        self.db.add_all.assert_not_called()

    def test_stale_processing_outbox_claim_is_requeued(self) -> None:
        now = datetime(2026, 12, 1, 12)
        self.service._now = lambda: now

        self.service._recover_stale_claims()

        self.assertEqual(self.db.execute.call_count, 2)
        requeue_statement = self.db.execute.call_args_list[0].args[0]
        fail_statement = self.db.execute.call_args_list[1].args[0]
        requeue_compiled = requeue_statement.compile()
        fail_compiled = fail_statement.compile()
        self.assertIn("locked_at <=", str(requeue_statement))
        self.assertIn("processing", requeue_compiled.params.values())
        self.assertIn("pending", requeue_compiled.params.values())
        self.assertIn("failed", fail_compiled.params.values())
        self.assertIn(
            datetime(2026, 12, 1, 11, 30),
            requeue_compiled.params.values(),
        )
        self.db.commit.assert_called_once()

    def test_stale_claim_recovery_obeys_maximum_attempts(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        NotificationOutboxEvent.__table__.create(engine)
        now = datetime(2026, 12, 1, 12)
        with Session(engine) as db:
            db.add_all(
                [
                    NotificationOutboxEvent(
                        event_key="recoverable",
                        event_type="listing_approved",
                        listing_id=1,
                        status="processing",
                        attempts=2,
                        available_at=now,
                        locked_at=datetime(2026, 12, 1, 11),
                    ),
                    NotificationOutboxEvent(
                        event_key="exhausted",
                        event_type="listing_approved",
                        listing_id=1,
                        status="processing",
                        attempts=NotificationOutboxService.MAX_EVENT_ATTEMPTS,
                        available_at=now,
                        locked_at=datetime(2026, 12, 1, 11),
                    ),
                    NotificationOutboxEvent(
                        event_key="still-active",
                        event_type="listing_approved",
                        listing_id=1,
                        status="processing",
                        attempts=NotificationOutboxService.MAX_EVENT_ATTEMPTS,
                        available_at=now,
                        locked_at=datetime(2026, 12, 1, 11, 40),
                    ),
                ],
            )
            db.commit()
            service = NotificationOutboxService(db)
            service._now = lambda: now

            service._recover_stale_claims()

            recoverable, exhausted, active = db.scalars(
                select(NotificationOutboxEvent).order_by(
                    NotificationOutboxEvent.outbox_event_id,
                ),
            ).all()
            self.assertEqual(recoverable.status, "pending")
            self.assertIsNone(recoverable.locked_at)
            self.assertEqual(exhausted.status, "failed")
            self.assertIsNone(exhausted.locked_at)
            self.assertIn("maximum recovery attempts", exhausted.last_error)
            self.assertEqual(active.status, "processing")
        engine.dispose()

    def test_ready_to_move_notifies_only_matched_landlords_once(self) -> None:
        profile = TenantRentalProfile(
            profile_id=5,
            tenant_id=6,
            participation_status="active",
            consent_version="v1",
            consented_at=datetime(2026, 12, 1, 8),
        )
        event = NotificationOutboxEvent(
            outbox_event_id=41,
            event_key="tenant-ready:5:2026-12-01T08:00:00",
            event_type="tenant_ready_to_move",
            tenant_profile_id=5,
            created_at=datetime(2026, 12, 1, 8),
        )
        first_vacancy = SimpleNamespace(vacancy_id=20)
        second_vacancy = SimpleNamespace(vacancy_id=21)
        first_listing = SimpleNamespace(landlord_id=9)
        second_listing = SimpleNamespace(landlord_id=10)
        self.db.get.return_value = profile
        self.db.scalar.return_value = 41
        self.service._profiles = Mock()
        self.service._profiles.list_eligible_vacancies.return_value = [
            (first_vacancy, first_listing, profile),
            (second_vacancy, first_listing, profile),
            (second_vacancy, second_listing, profile),
        ]
        self.service._vacancy_alert_channel_ids = Mock(
            return_value=({9}, {10}),
        )
        self.service._enqueue_notifications = Mock()

        self.service._dispatch_tenant_ready_to_move(event)

        self.service._enqueue_notifications.assert_called_once()
        call = self.service._enqueue_notifications.call_args.kwargs
        self.assertEqual(call["tenant_ids"], [9, 10])
        self.assertEqual(call["tenant_profile_ids"], {9: 5, 10: 5})
        self.assertEqual(call["vacancy_ids_by_user"], {9: 20, 10: 21})
        self.assertEqual(
            {
                landlord_id: listing.landlord_id
                for landlord_id, listing in call["listings_by_user"].items()
            },
            {9: 9, 10: 10},
        )
        self.assertNotIn("6", call["body"])
        self.assertEqual(call["notification_type"], "vacancy_match")

    def test_superseded_ready_to_move_event_does_not_duplicate_alerts(
        self,
    ) -> None:
        profile = TenantRentalProfile(
            profile_id=5,
            tenant_id=6,
            participation_status="active",
            consent_version="v1",
            consented_at=datetime(2026, 12, 1, 8),
        )
        event = NotificationOutboxEvent(
            outbox_event_id=41,
            event_key="tenant-ready:5:2026-12-01T08:00:00",
            event_type="tenant_ready_to_move",
            tenant_profile_id=5,
        )
        self.db.get.return_value = profile
        self.db.scalar.return_value = 42
        self.service._profiles = Mock()
        self.service._enqueue_notifications = Mock()

        self.service._dispatch_tenant_ready_to_move(event)

        self.service._profiles.list_eligible_vacancies.assert_not_called()
        self.service._enqueue_notifications.assert_not_called()

    def test_open_vacancy_alerts_only_repository_eligible_tenants(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=44,
            event_key="vacancy-lifecycle:44",
            event_type="vacancy_available",
            vacancy_id=20,
            created_at=datetime(2026, 12, 1, 8),
        )
        vacancy = SimpleNamespace(
            vacancy_id=20,
            listing_id=12,
            status="open",
            expires_at=None,
            monthly_rent=Decimal("4000.00"),
            availability_date=datetime(2026, 12, 15).date(),
        )
        listing = SimpleNamespace(
            listing_id=12,
            landlord_id=9,
            status="active",
            availability_status="available",
            title="Garden room",
            area=SimpleNamespace(name="Rosebank"),
        )
        eligible_profile = SimpleNamespace(profile_id=5, tenant_id=6)
        self.db.get.return_value = vacancy
        self.db.scalar.return_value = "approved"
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = listing
        self.service._profiles = Mock()
        self.service._profiles.list_eligible_profiles.side_effect = [
            [eligible_profile],
            [],
        ]
        self.service._vacancy_alert_channel_ids = Mock(
            return_value=({6}, set()),
        )
        self.service._enqueue_notifications = Mock()
        self.service._now = lambda: datetime(2026, 12, 1, 9)

        self.service._dispatch_vacancy(event)

        call = self.service._enqueue_notifications.call_args.kwargs
        self.assertEqual(call["tenant_ids"], [6])
        self.assertEqual(call["tenant_profile_ids"], {6: 5})
        self.assertEqual(call["vacancy_id"], 20)
        self.assertEqual(
            [
                query.kwargs["offset"]
                for query in (
                    self.service._profiles.list_eligible_profiles.call_args_list
                )
            ],
            [0, 1],
        )

    def test_paused_ready_to_move_profile_creates_no_landlord_alerts(
        self,
    ) -> None:
        profile = TenantRentalProfile(
            profile_id=5,
            tenant_id=6,
            participation_status="paused",
            consent_version="v1",
            consented_at=datetime(2026, 12, 1, 8),
        )
        event = NotificationOutboxEvent(
            outbox_event_id=41,
            event_key="tenant-ready:5:2026-12-01T08:00:00",
            event_type="tenant_ready_to_move",
            tenant_profile_id=5,
        )
        self.db.get.return_value = profile
        self.service._profiles = Mock()
        self.service._enqueue_notifications = Mock()

        self.service._dispatch_tenant_ready_to_move(event)

        self.service._profiles.list_eligible_vacancies.assert_not_called()
        self.service._enqueue_notifications.assert_not_called()

    def test_enquiry_event_creates_private_in_app_notification(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=33,
            event_key="enquiry-update:33",
            event_type="enquiry_updated",
            contact_request_history_id=81,
            available_at=datetime(2026, 12, 1, 10),
        )
        history = SimpleNamespace(
            history_id=81,
            request_id=41,
            actor_user_id=6,
            to_status="pending",
        )
        request = SimpleNamespace(request_id=41, listing_id=12, tenant_id=6)
        listing = SimpleNamespace(
            listing_id=12,
            landlord_id=9,
            title="Garden room",
        )
        self.db.get.side_effect = [history, request]
        self.db.scalar.return_value = None
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = listing

        self.service._dispatch_enquiry(event)

        notification = self.db.add.call_args.args[0]
        self.assertEqual(notification.recipient_user_id, 9)
        self.assertEqual(notification.contact_request_id, 41)
        self.assertEqual(notification.event_type, "enquiry_updated")
        self.assertTrue(notification.in_app_visible)
        self.assertEqual(notification.whatsapp_delivery_status, "skipped")
        self.assertEqual(notification.delivery_attempts[0].channel, "in_app")
        self.assertEqual(notification.delivery_attempts[0].outcome, "success")
        self.assertNotIn("tenant", notification.body.lower())

    def test_viewing_event_links_the_original_enquiry_without_whatsapp(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=34,
            event_key="viewing-update:34",
            event_type="viewing_updated",
            lead_history_id=90,
            available_at=datetime(2026, 12, 1, 10),
        )
        history = SimpleNamespace(
            history_id=90,
            lead_id=25,
            actor_user_id=8,
            to_stage="VIEWING_SCHEDULED",
        )
        lead = SimpleNamespace(
            lead_id=25,
            listing_id=12,
            tenant_id=6,
            landlord_id=8,
            contact_request_id=41,
        )
        listing = SimpleNamespace(
            listing_id=12,
            title="Garden room",
        )
        self.db.get.side_effect = [history, lead]
        self.db.scalar.return_value = None
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = listing

        self.service._dispatch_viewing(event)

        notification = self.db.add.call_args.args[0]
        self.assertEqual(notification.recipient_user_id, 6)
        self.assertEqual(notification.lead_id, 25)
        self.assertEqual(notification.contact_request_id, 41)
        self.assertEqual(notification.event_type, "viewing_updated")
        self.assertEqual(notification.whatsapp_delivery_status, "skipped")

    def test_disabled_enquiry_notifications_are_not_created(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=33,
            event_key="enquiry-update:33",
            event_type="enquiry_updated",
            contact_request_history_id=81,
            created_at=datetime(2026, 12, 1, 10),
        )
        self.db.scalars.return_value.all.return_value = [
            NotificationPreference(
                user_id=9,
                event_category="enquiry_updates",
                channel="in_app",
                enabled=False,
            ),
        ]

        self.service._create_in_app_notification(
            event=event,
            recipient_user_id=9,
            event_type="enquiry_updated",
            title="An enquiry changed",
            body="An enquiry was updated.",
            listing_id=12,
        )

        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_preference_filter_requires_prior_consent_for_event(self) -> None:
        event_time = datetime(2026, 12, 1, 10)
        self.db.scalars.return_value.all.return_value = [
            NotificationPreference(
                user_id=1,
                event_category="vacancy_match",
                channel="in_app",
                enabled=True,
                consented_at=datetime(2026, 11, 30, 10),
            ),
            NotificationPreference(
                user_id=2,
                event_category="vacancy_match",
                channel="in_app",
                enabled=True,
                consented_at=datetime(2026, 12, 2, 10),
            ),
            NotificationPreference(
                user_id=3,
                event_category="vacancy_match",
                channel="in_app",
                enabled=False,
            ),
        ]

        eligible = self.service._preference_user_ids(
            [1, 2, 3, 4],
            event_category="vacancy_match",
            channel="in_app",
            event_created_at=event_time,
            default_enabled=False,
        )

        self.assertEqual(eligible, {1})

    def test_saved_search_in_app_alert_uses_global_preference(self) -> None:
        event_time = datetime(2026, 12, 1, 10)
        event = SimpleNamespace(
            event_key="listing-approved:12:1",
            event_type="listing_approved",
            listing_id=12,
            created_at=event_time,
            available_at=event_time,
        )
        listing = SimpleNamespace(
            listing_id=12,
            title="Garden room",
            area=SimpleNamespace(name="Central"),
            monthly_rent=Decimal("4200.00"),
            status="active",
        )
        self.db.scalar.return_value = "approved"
        self.db.scalars.return_value.all.side_effect = [
            [
                NotificationPreference(
                    user_id=6,
                    event_category="saved_search",
                    channel="in_app",
                    enabled=True,
                    consented_at=datetime(2026, 11, 30, 10),
                ),
            ],
            [
                NotificationPreference(
                    user_id=6,
                    event_category="saved_search",
                    channel="whatsapp",
                    enabled=False,
                ),
            ],
            [],
            [],
            [],
        ]
        self.service._listings = Mock()
        self.service._listings.get_by_id.return_value = listing
        self.service._saved_searches = Mock()
        self.service._saved_searches.matching_tenant_ids.return_value = [6]

        self.service._dispatch_listing_approval(event)

        notifications = self.db.add_all.call_args.args[0]
        self.assertEqual(len(notifications), 1)
        self.assertTrue(notifications[0].in_app_visible)
        self.assertEqual(notifications[0].whatsapp_delivery_status, "skipped")
        self.assertEqual(
            notifications[0].event_type,
            "saved_search_match",
        )

    def test_matching_alert_channels_have_separate_explicit_preferences(
        self,
    ) -> None:
        self.db.scalars.return_value.all.return_value = []
        listing = Listing(
            listing_id=12,
            monthly_rent=Decimal("4200.00"),
        )
        event = SimpleNamespace(
            event_key="vacancy-lifecycle:14",
            created_at=datetime(2026, 12, 1),
            available_at=datetime(2026, 12, 1),
        )

        self.service._enqueue_notifications(
            event=event,
            tenant_ids=[6, 7],
            in_app_tenant_ids={7},
            whatsapp_tenant_ids={6},
            listing=listing,
            vacancy_id=20,
            notification_type="vacancy_match",
            title="A vacancy may match your rental profile",
            body="A room is available.",
        )

        notifications = self.db.add_all.call_args.args[0]
        self.assertEqual(len(notifications), 2)
        self.assertEqual(
            [notification.recipient_user_id for notification in notifications],
            [6, 7],
        )
        self.assertEqual(
            [notification.whatsapp_delivery_status for notification in notifications],
            ["pending", "skipped"],
        )
        self.assertEqual(
            [notification.in_app_visible for notification in notifications],
            [False, True],
        )
        self.assertTrue(
            all(
                notification.interest_id is None
                and notification.vacancy_id == 20
                for notification in notifications
            ),
        )
        self.assertEqual(notifications[0].status, "pending")
        self.assertEqual(notifications[1].status, "sent")
        self.assertEqual(notifications[1].notification_type, "vacancy_match")
        self.assertEqual(
            notifications[1].delivery_attempts[0].channel,
            "in_app",
        )

    def test_daily_saved_search_events_are_grouped_idempotently(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=77,
            event_key="saved-search-match:77:9",
            event_type="saved_search_match",
        )
        notification = RentalInterestNotification(
            notification_id=15,
            recipient_user_id=6,
            event_key="daily-digest",
            digest_key="saved-search:6:2026-12-02T07:00:00",
            digest_count=0,
            event_type="saved_search_match",
            notification_type="saved_search",
            title="Your saved-search daily digest",
            body="1 new vacancy recommendation matches your saved searches.",
            status="pending",
            scheduled_at=datetime(2026, 12, 2, 7),
            in_app_visible=True,
            whatsapp_delivery_status="skipped",
        )
        self.db.scalar.side_effect = [
            None,
            notification,
            None,
            notification,
        ]
        self.service._now = lambda: datetime(2026, 12, 1, 12)

        for source_key in ("saved-search-match:77:9", "saved-search-match:78:9"):
            self.service._enqueue_digest_notification(
                event=event,
                tenant_id=6,
                listing_id=12,
                vacancy_id=20,
                saved_search_id=9,
                source_key=source_key,
                scheduled_at=datetime(2026, 12, 2, 7),
                in_app_visible=True,
                whatsapp_enabled=False,
            )

        digest_items = [
            call.args[0]
            for call in self.db.add.call_args_list
            if isinstance(call.args[0], NotificationDigestItem)
        ]
        self.assertEqual(notification.digest_count, 2)
        self.assertIn("2 new vacancy recommendations", notification.body)
        self.assertEqual(len(digest_items), 2)
        self.assertEqual(
            {item.listing_id for item in digest_items},
            {12},
        )

    def test_digest_source_key_prevents_duplicate_recommendations(self) -> None:
        self.db.scalar.return_value = 41

        self.service._enqueue_digest_notification(
            event=NotificationOutboxEvent(outbox_event_id=77),
            tenant_id=6,
            listing_id=12,
            vacancy_id=20,
            saved_search_id=9,
            source_key="saved-search-match:77:9",
            scheduled_at=datetime(2026, 12, 2, 7),
            in_app_visible=True,
            whatsapp_enabled=False,
        )

        self.db.add.assert_not_called()
        self.db.commit.assert_not_called()

    def test_existing_notification_is_not_added_again_on_event_retry(self) -> None:
        self.db.scalars.return_value.all.return_value = [
            "vacancy-lifecycle:14:6",
        ]
        listing = Listing(
            listing_id=12,
            monthly_rent=Decimal("4200.00"),
        )
        event = SimpleNamespace(
            event_key="vacancy-lifecycle:14",
            created_at=datetime(2026, 12, 1),
        )

        self.service._enqueue_notifications(
            event=event,
            tenant_ids=[6],
            in_app_tenant_ids=set(),
            whatsapp_tenant_ids=set(),
            listing=listing,
            vacancy_id=20,
            notification_type="vacancy_match",
            title="A vacancy may match",
            body="A room is available.",
        )

        self.db.add_all.assert_not_called()
        self.db.commit.assert_not_called()

    def test_closure_cancels_only_pending_delivery_and_no_closure_message(
        self,
    ) -> None:
        event = SimpleNamespace(vacancy_id=20, outbox_event_id=15)

        self.service._cancel_pending_vacancy_alerts(event)

        self.assertEqual(self.db.execute.call_count, 2)
        self.db.add.assert_not_called()
        self.db.commit.assert_called_once()

    def test_outbox_retries_then_moves_past_attempt_limit_to_failed(self) -> None:
        event = NotificationOutboxEvent(
            outbox_event_id=8,
            event_key="event-8",
            event_type="vacancy_available",
            vacancy_id=20,
            status="processing",
            attempts=5,
        )
        self.db.get.return_value = event

        self.service._retry_or_fail(8, RuntimeError("unavailable"))

        self.assertEqual(event.status, "failed")
        self.assertIsNone(event.locked_at)
        self.assertEqual(event.last_error, "unavailable")
        self.db.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
