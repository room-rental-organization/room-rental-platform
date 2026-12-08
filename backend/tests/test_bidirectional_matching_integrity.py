from datetime import datetime
from time import perf_counter
from unittest.mock import Mock

import pytest
from sqlalchemy import event, func, inspect, select
from sqlalchemy.orm import Session

from app.models.area import Area
from app.models.contact_request import ContactRequest
from app.models.lead import Lead
from app.models.notification_outbox_event import NotificationOutboxEvent
from app.models.notification_preference import NotificationPreference
from app.models.rental_interest_notification import NotificationDeliveryAttempt, RentalInterestNotification
from app.models.tenant_rental_profile import TenantRentalProfile
from app.models.user import User
from app.models.vacancy_match_exposure import VacancyMatchExposure
from app.schemas.vacancy import VacancyCreateRequest
from app.services.contact_request_service import ContactRequestMatchAttributionError, ContactRequestService
from app.services.notification_outbox_service import NotificationOutboxService
from app.services.rental_interest_notification_service import RentalInterestNotificationService
from app.services.tenant_rental_profile_service import TenantRentalProfileService
from app.services.vacancy_matching_service import VacancyMatchingService
from app.services.vacancy_service import VacancyService

from test_bulk_vacancies import seed
from test_core_inventory_api import api, inventory_engine


def setup_matches(api, engine, count=1):
    _, rooms = seed(api, engine, count)
    day = datetime.now().date()
    with Session(engine) as db:
        profile = TenantRentalProfile(tenant_id=3)
        profile.minimum_budget = 2000
        profile.maximum_budget = 4000
        profile.expected_move_in_date = day
        profile.preferred_room_type = "single_room"
        profile.participation_status = "active"
        profile.consent_version = TenantRentalProfileService.CURRENT_CONSENT_VERSION
        profile.consented_at = datetime.now()
        profile.preferred_locations = [db.get(Area, 1)]
        db.add(profile)
        db.commit()
        service = VacancyService(db)
        vacancy_ids = []
        for listing_id in range(100, 100 + len(rooms)):
            vacancy = service.create(listing_id, 1, VacancyCreateRequest(availability_date=day, monthly_rent=3000))
            vacancy_ids.append(service.open(vacancy.vacancy_id, 1).vacancy_id)
        return vacancy_ids, profile.profile_id


def test_reviewed_match_rejects_stale_episode_and_preserves_daily_attribution(api, inventory_engine):
    vacancies, _ = setup_matches(api, inventory_engine)
    vacancy_id = vacancies[0]
    with Session(inventory_engine) as db:
        service = VacancyMatchingService(db)
        first = service.find_for_tenant(3, limit=10, offset=0).items[0]
        candidates = service.find_for_landlord(vacancy_id, 1, limit=10, offset=0)
        assert candidates.items[0].compatibility_score == first.compatibility_score
        assert candidates.items[0].criteria == first.criteria
        candidate = candidates.items[0].model_dump()
        assert "tenant_id" not in candidate and "email" not in candidate["profile"]

        other = ContactRequestService(db)
        other._verification = Mock()
        vacancy_service = VacancyService(db)
        vacancy_service.pause(vacancy_id, 1)
        vacancy_service.resume(vacancy_id, 1)
        with pytest.raises(ContactRequestMatchAttributionError, match="no longer current"):
            other.create_request(3, 100, first.match_exposure_id, match_review=first.match_review)
        second = service.find_for_tenant(3, limit=10, offset=0).items[0]
        assert second.match_exposure_id == first.match_exposure_id
        assert second.match_review != first.match_review
        with pytest.raises(ContactRequestMatchAttributionError):
            other.create_request(3, 100, second.match_exposure_id, match_review="invalid proof")
        assert db.scalar(select(func.count()).select_from(ContactRequest)) == 0
        assert db.scalar(select(func.count()).select_from(VacancyMatchExposure)) == 1
        def assign_test_identities(session, _context, _instances):
            # Legacy PostgreSQL bigint identity columns do not auto-increment in this SQLite fixture.
            for item in session.new:
                for column in inspect(item).mapper.primary_key:
                    if column.identity is not None and getattr(item, column.key) is None:
                        setattr(item, column.key, 501)

        event.listen(db, "before_flush", assign_test_identities)
        request = other.create_request(3, 100, second.match_exposure_id, match_review=second.match_review)
        assert request.match_exposure_id == second.match_exposure_id
        assert request.vacancy_id == vacancy_id
        lead = db.scalar(select(Lead).where(Lead.contact_request_id == request.request_id))
        assert lead.vacancy_id == vacancy_id
        assert lead.billing_eligible is False


@pytest.mark.parametrize("change", ["replace", "withdraw", "suspend"])
def test_old_exposure_cannot_attach_to_an_ineligible_rental(api, inventory_engine, change):
    vacancies, _ = setup_matches(api, inventory_engine)
    with Session(inventory_engine) as db:
        service = VacancyMatchingService(db)
        match = service.find_for_tenant(3, limit=10, offset=0).items[0]
        if change == "replace":
            vacancy_service = VacancyService(db)
            vacancy_service.cancel(vacancies[0], 1)
            replacement = vacancy_service.create(100, 1, VacancyCreateRequest(
                availability_date=datetime.now().date(), monthly_rent=3150,
            ))
            vacancy_service.open(replacement.vacancy_id, 1)
        elif change == "withdraw":
            TenantRentalProfileService(db).withdraw(3)
        else:
            db.get(User, 3).is_suspended = True
            db.commit()
        contact = ContactRequestService(db)
        contact._verification = Mock()
        with pytest.raises(ContactRequestMatchAttributionError):
            contact.create_request(3, 100, match.match_exposure_id, match_review=match.match_review)
        assert db.scalar(select(func.count()).select_from(ContactRequest)) == 0


def test_delayed_closure_preserves_the_new_availability_alert(api, inventory_engine):
    vacancies, profile_id = setup_matches(api, inventory_engine)
    vacancy_id = vacancies[0]
    with Session(inventory_engine) as db:
        vacancy_service = VacancyService(db)
        vacancy_service.pause(vacancy_id, 1)
        vacancy_service.resume(vacancy_id, 1)
        outbox = NotificationOutboxService(db)
        older, closure, newer = db.scalars(select(NotificationOutboxEvent).where(
            NotificationOutboxEvent.vacancy_id == vacancy_id,
        ).order_by(NotificationOutboxEvent.outbox_event_id)).all()
        for index, entry in enumerate((older, newer), start=1):
            db.add(RentalInterestNotification(
                notification_id=index, recipient_user_id=3, vacancy_id=vacancy_id, listing_id=100,
                tenant_profile_id=profile_id, in_app_visible=False, event_key=entry.event_key + ":3",
                event_type="vacancy_match", title="Fixture alert", body="Fixture match",
                status="pending", whatsapp_delivery_status="pending",
            ))
        db.commit()

        outbox._cancel_pending_vacancy_alerts(closure)
        assert db.get(RentalInterestNotification, 1).whatsapp_delivery_status == "skipped"
        assert db.get(RentalInterestNotification, 2).whatsapp_delivery_status == "pending"
        assert older.status == "processed"
        assert newer.status == "pending"
        outbox._enqueue_notifications = Mock()
        outbox._dispatch_vacancy(older)
        outbox._enqueue_notifications.assert_not_called()


@pytest.mark.parametrize("paused", [False, True])
def test_in_app_activation_rechecks_consent_on_already_queued_match(api, inventory_engine, paused):
    vacancies, profile_id = setup_matches(api, inventory_engine)
    provider = Mock()
    with Session(inventory_engine) as db:
        source = db.scalar(select(NotificationOutboxEvent).where(
            NotificationOutboxEvent.vacancy_id == vacancies[0],
        ))
        db.add(RentalInterestNotification(
            notification_id=1, recipient_user_id=3, vacancy_id=vacancies[0], listing_id=100,
            tenant_profile_id=profile_id, in_app_visible=True, event_key=source.event_key + ":3",
            event_type="vacancy_match", title="Fixture alert", body="Fixture match",
            status="pending", whatsapp_delivery_status="pending", scheduled_at=datetime(2025, 1, 1),
        ))
        db.add(NotificationPreference(
            preference_id=1, user_id=3, event_category="vacancy_match", channel="in_app",
            enabled=True, consented_at=datetime(2025, 1, 1),
        ))
        if paused:
            # Isolate this check from the separate consent mutation cleanup.
            db.get(TenantRentalProfile, profile_id).participation_status = "paused"
        db.commit()

        def assign_attempt_identity(_mapper, _connection, attempt):
            attempt.delivery_attempt_id = 1

        event.listen(NotificationDeliveryAttempt, "before_insert", assign_attempt_identity)
        try:
            RentalInterestNotificationService(db, provider)._activate_due_in_app()
        finally:
            event.remove(NotificationDeliveryAttempt, "before_insert", assign_attempt_identity)
        updated = db.get(RentalInterestNotification, 1)
        assert updated.in_app_visible is not paused
        if paused:
            assert updated.delivery_attempts == []
        else:
            assert updated.status == "sent"
            assert [attempt.outcome for attempt in updated.delivery_attempts] == ["success"]
    provider.send_template.assert_not_called()


@pytest.mark.parametrize("size", [1, 10, 25])
def test_record_matching_read_performance(api, inventory_engine, size):
    vacancies, _ = setup_matches(api, inventory_engine, size)
    statements = []

    def count_statement(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(inventory_engine, "before_cursor_execute", count_statement)
    try:
        with Session(inventory_engine) as db:
            matching = VacancyMatchingService(db)
            start = perf_counter()
            tenant = matching.find_for_tenant(3, limit=50, offset=0)
            tenant_ms = (perf_counter() - start) * 1000
            tenant_sql = len(statements)
            statements.clear()
            start = perf_counter()
            owner = matching.find_for_landlord(vacancies[0], 1, limit=50, offset=0)
            owner_ms = (perf_counter() - start) * 1000
            owner_sql = len(statements)
            assert len(tenant.items) == size and len(owner.items) == 1
            assert tenant_sql <= 18 and owner_sql <= 15
            print(f"matching sample={size} tenant_sql={tenant_sql} tenant_ms={tenant_ms:.2f} "
                  f"landlord_sql={owner_sql} landlord_ms={owner_ms:.2f}")
    finally:
        event.remove(inventory_engine, "before_cursor_execute", count_statement)
