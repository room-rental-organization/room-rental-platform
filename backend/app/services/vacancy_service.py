from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.contact_request import ContactRequest
from app.models.lead import Lead
from app.models.listing import Listing
from app.models.user import User
from app.models.vacancy import Occupancy, Vacancy, VacancyLifecycleEvent
from app.repositories.contact_request_repository import ContactRequestRepository
from app.repositories.lead_repository import LeadRepository
from app.repositories.listing_repository import ListingRepository
from app.repositories.role_repository import RoleRepository
from app.repositories.vacancy_repository import (
    ACTIVE_STATUSES,
    VacancyRepository,
)
from app.services.notification_outbox_service import (
    NotificationOutboxService,
)
from app.services.inventory_workflow_guard import lock_listing_workflow
from app.services.security_audit_service import (
    actor_role_for_user,
    record_security_audit,
)
from app.schemas.vacancy import (
    VacancyCreateRequest,
    VacancyResponse,
    OccupancyResponse,
    VacancyCompletionRequest,
    VacancyCompletionResponse,
    VacancyLifecycleEventResponse,
    VacancySummaryResponse,
    VacancyUpdateRequest,
)


class VacancyError(Exception):
    pass


class VacancyNotFoundError(VacancyError):
    pass


class VacancyForbiddenError(VacancyError):
    pass


class VacancyConflictError(VacancyError):
    pass


class VacancyStateError(VacancyError):
    pass


class VacancyValidationError(VacancyError):
    pass


class VacancyService:
    UPCOMING = "upcoming"
    OPEN = "open"
    PAUSED = "paused"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

    def __init__(self, db: Session) -> None:
        self._db = db
        self._vacancies = VacancyRepository(db)
        self._listings = ListingRepository(db)
        self._contact_requests = ContactRequestRepository(db)
        self._leads = LeadRepository(db)
        self._roles = RoleRepository(db)
        self._notification_outbox = NotificationOutboxService(db)

    def create(
        self,
        listing_id: int,
        actor_user_id: int,
        changes: VacancyCreateRequest,
        *,
        is_admin: bool = False,
        today: date | None = None,
    ) -> VacancyResponse:
        lock_listing_workflow(
            self._db, listing_id, VacancyConflictError,
            landlord_id=None if is_admin else actor_user_id,
            missing=VacancyNotFoundError("Room not found."),
        )
        listing = self._listings.get_by_id(listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        if not is_admin and listing.landlord_id != actor_user_id:
            raise VacancyForbiddenError(
                "Only the listing landlord or an administrator can manage vacancies.",
            )
        self._validate_availability_date(changes.availability_date, today)
        if self._vacancies.get_active_for_listing(listing_id) is not None:
            raise VacancyConflictError(
                "The room already has an active vacancy.",
            )

        try:
            vacancy = self._stage_upcoming(listing, actor_user_id, changes)
            self._commit()
        except IntegrityError as exc:
            self._db.rollback()
            if self._vacancies.get_active_for_listing(listing_id) is not None:
                raise VacancyConflictError(
                    "The room already has an active vacancy.",
                ) from exc
            raise
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return VacancyResponse.model_validate(vacancy)

    def _stage_upcoming(
        self,
        listing: Listing,
        actor_user_id: int,
        changes: VacancyCreateRequest,
        *,
        caller_owns_rollback: bool = False,
        actor_role: str | None = None,
    ) -> Vacancy:
        """Stage a vacancy and its creation records for an already validated listing."""
        vacancy = Vacancy(
            listing_id=listing.listing_id,
            availability_date=changes.availability_date,
            monthly_rent=changes.monthly_rent,
            status=self.UPCOMING,
            expires_at=changes.expires_at,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self._vacancies.add(vacancy)
        self._record_event(
            vacancy,
            event_type="created",
            previous_status=None,
            new_status=self.UPCOMING,
            actor_user_id=actor_user_id,
            caller_owns_rollback=caller_owns_rollback,
            audit_actor_role=actor_role,
        )
        return vacancy

    def list_for_landlord(self, landlord_id: int) -> list[VacancyResponse]:
        return [
            VacancyResponse.model_validate(vacancy)
            for vacancy in self._vacancies.list_for_landlord(landlord_id)
        ]

    def list_all(self) -> list[VacancyResponse]:
        return [
            VacancyResponse.model_validate(vacancy)
            for vacancy in self._vacancies.list_all()
        ]

    def get(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
    ) -> VacancyResponse:
        vacancy = self._vacancies.get_by_id(vacancy_id)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        return VacancyResponse.model_validate(vacancy)

    def update(
        self,
        vacancy_id: int,
        actor_user_id: int,
        changes: VacancyUpdateRequest,
        *,
        is_admin: bool = False,
        today: date | None = None,
    ) -> VacancyResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else actor_user_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        self._require_editable(vacancy)

        availability_date = (
            changes.availability_date
            if changes.availability_date is not None
            else vacancy.availability_date
        )
        expires_at = (
            changes.expires_at
            if "expires_at" in changes.model_fields_set
            else vacancy.expires_at
        )
        self._validate_availability_date(availability_date, today)
        if expires_at is not None and expires_at.date() < availability_date:
            raise VacancyValidationError(
                "Expiration must not be earlier than the availability date.",
            )

        changed_fields: list[str] = []
        if (
            changes.availability_date is not None
            and changes.availability_date != vacancy.availability_date
        ):
            vacancy.availability_date = changes.availability_date
            changed_fields.append("availability_date")
        if (
            changes.monthly_rent is not None
            and changes.monthly_rent != vacancy.monthly_rent
        ):
            vacancy.monthly_rent = changes.monthly_rent
            changed_fields.append("monthly_rent")
        if (
            "expires_at" in changes.model_fields_set
            and expires_at != vacancy.expires_at
        ):
            vacancy.expires_at = expires_at
            changed_fields.append("expires_at")
        if changed_fields:
            vacancy.updated_at = datetime.now()
            self._record_event(
                vacancy,
                event_type="updated",
                previous_status=vacancy.status,
                new_status=vacancy.status,
                actor_user_id=actor_user_id,
                event_metadata={"changed_fields": changed_fields},
            )
        self._commit()
        return VacancyResponse.model_validate(vacancy)

    def open(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
        today: date | None = None,
    ) -> VacancyResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else actor_user_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        if vacancy.status not in {self.UPCOMING, self.PAUSED}:
            raise VacancyStateError(
                f"A vacancy in {vacancy.status} state cannot be opened.",
            )
        self._validate_availability_date(vacancy.availability_date, today)
        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        previous_status = vacancy.status
        vacancy.status = self.OPEN
        listing.availability_status = "available"
        vacancy.updated_at = datetime.now()
        self._record_event(
            vacancy,
            event_type="opened",
            previous_status=previous_status,
            new_status=vacancy.status,
            actor_user_id=actor_user_id,
        )
        self._commit()
        return VacancyResponse.model_validate(vacancy)

    def pause(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
    ) -> VacancyResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else actor_user_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        if vacancy.status != self.OPEN:
            raise VacancyStateError(
                "Only an open vacancy can be paused.",
            )
        previous_status = vacancy.status
        vacancy.status = self.PAUSED
        vacancy.updated_at = datetime.now()
        self._record_event(
            vacancy,
            event_type="paused",
            previous_status=previous_status,
            new_status=vacancy.status,
            actor_user_id=actor_user_id,
        )
        self._commit()
        return VacancyResponse.model_validate(vacancy)

    def resume(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
        today: date | None = None,
    ) -> VacancyResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else actor_user_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        if vacancy.status != self.PAUSED:
            raise VacancyStateError(
                "Only a paused vacancy can be resumed.",
            )
        self._validate_availability_date(vacancy.availability_date, today)
        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        previous_status = vacancy.status
        vacancy.status = self.OPEN
        listing.availability_status = "available"
        vacancy.updated_at = datetime.now()
        self._record_event(
            vacancy,
            event_type="resumed",
            previous_status=previous_status,
            new_status=vacancy.status,
            actor_user_id=actor_user_id,
        )
        self._commit()
        return VacancyResponse.model_validate(vacancy)

    def cancel(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
    ) -> VacancyResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else actor_user_id, allow_archived=True)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        if vacancy.status in {self.FILLED, self.CANCELLED, self.EXPIRED}:
            raise VacancyStateError(
                f"A {vacancy.status} vacancy cannot be cancelled.",
            )
        previous_status = vacancy.status
        vacancy.status = self.CANCELLED
        vacancy.completed_at = datetime.now()
        vacancy.updated_at = vacancy.completed_at
        self._record_event(
            vacancy,
            event_type="cancelled",
            previous_status=previous_status,
            new_status=vacancy.status,
            actor_user_id=actor_user_id,
        )
        self._commit()
        return VacancyResponse.model_validate(vacancy)

    def expire(
        self,
        vacancy_id: int,
        *,
        now: datetime | None = None,
    ) -> bool:
        self._lock_vacancy_workflow(vacancy_id, allow_archived=True)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        if (
            vacancy.status not in ACTIVE_STATUSES
            or vacancy.expires_at is None
        ):
            return False

        current_time = now or datetime.now(vacancy.expires_at.tzinfo)
        expires_at = vacancy.expires_at
        if expires_at.tzinfo is not None and current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=expires_at.tzinfo)
        elif expires_at.tzinfo is None and current_time.tzinfo is not None:
            current_time = current_time.replace(tzinfo=None)
        if expires_at > current_time:
            return False

        previous_status = vacancy.status
        vacancy.status = self.EXPIRED
        vacancy.completed_at = current_time
        vacancy.updated_at = current_time
        self._record_event(
            vacancy,
            event_type="expired",
            previous_status=previous_status,
            new_status=vacancy.status,
            actor_user_id=None,
            actor_type="system",
        )
        self._commit()
        return True

    def expire_due_vacancies(self, *, now: datetime | None = None) -> int:
        current_time = now or datetime.now()
        due_vacancy_ids = self._vacancies.list_due_for_expiry(current_time)
        expired = 0
        for vacancy_id in due_vacancy_ids:
            if self.expire(vacancy_id, now=current_time):
                expired += 1
            else:
                # A stale candidate must release its locks before the next property.
                self._db.rollback()
        return expired

    def complete(
        self,
        vacancy_id: int,
        landlord_id: int,
        changes: VacancyCompletionRequest,
        *,
        is_admin: bool = False,
    ) -> VacancyCompletionResponse:
        self._lock_vacancy_workflow(vacancy_id, None if is_admin else landlord_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        if vacancy.status != self.OPEN:
            raise VacancyStateError(
                "Only an open vacancy can be marked as filled.",
            )
        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        if not is_admin and listing.landlord_id != landlord_id:
            raise VacancyForbiddenError(
                "Only the listing landlord or an administrator can fill this vacancy.",
            )
        tenant = self._db.get(User, changes.tenant_id)
        if tenant is None:
            raise VacancyValidationError("The selected tenant does not exist.")
        if not any(
            role.name == "tenant"
            for role in self._roles.list_for_user(changes.tenant_id)
        ):
            raise VacancyValidationError(
                "The selected account does not have the tenant role.",
            )
        if changes.move_in_date < vacancy.availability_date:
            raise VacancyValidationError(
                "Move-in date cannot be earlier than vacancy availability.",
            )

        selected_lead: Lead | None = None
        selected_request: ContactRequest | None = None
        if changes.lead_id is not None:
            selected_lead = self._leads.get_by_id(
                changes.lead_id,
                for_update=True,
            )
            if (
                selected_lead is None
                or selected_lead.listing_id != vacancy.listing_id
                or selected_lead.landlord_id != listing.landlord_id
                or selected_lead.tenant_id != changes.tenant_id
            ):
                raise VacancyValidationError(
                    "The selected lead must belong to this room and tenant.",
                )
            if selected_lead.vacancy_id not in {None, vacancy.vacancy_id}:
                raise VacancyValidationError(
                    "The selected lead is associated with a different vacancy.",
                )
            if selected_lead.stage != "INTERESTED":
                raise VacancyStateError(
                    "Only an interested lead can be recorded as the tenant for this vacancy.",
                )
            if selected_lead.dispute_status == "open":
                raise VacancyStateError(
                    "Resolve the selected lead's open dispute before filling this vacancy.",
                )
            selected_request = self._contact_requests.get_by_id(
                selected_lead.contact_request_id,
                for_update=True,
            )
            if (
                selected_request is None
                or selected_request.status not in {"pending", "approved"}
                or selected_request.listing_id != vacancy.listing_id
                or selected_request.tenant_id != changes.tenant_id
                or selected_request.vacancy_id
                not in {None, vacancy.vacancy_id}
            ):
                raise VacancyStateError(
                    "The selected lead must have an active enquiry for this vacancy.",
                )

        contact_requests = self._contact_requests.list_for_vacancy(
            vacancy_id,
            for_update=True,
        )
        if selected_request is not None and all(
            request.request_id != selected_request.request_id
            for request in contact_requests
        ):
            contact_requests.append(selected_request)
        leads = self._leads.list_for_vacancy(vacancy_id, for_update=True)
        if selected_lead is not None and all(
            lead.lead_id != selected_lead.lead_id for lead in leads
        ):
            leads.append(selected_lead)
        if any(lead.dispute_status == "open" for lead in leads):
            raise VacancyStateError(
                "Resolve open lead disputes associated with this vacancy before filling it.",
            )
        if (
            selected_lead is None
            and any(lead.tenant_id == changes.tenant_id for lead in leads)
        ):
            raise VacancyValidationError(
                "Select the tenant's associated lead to preserve its rental history.",
            )

        unlinked_enquiry_count = (
            self._contact_requests.count_unlinked_active_for_listing(
                vacancy.listing_id,
            )
        )
        if (
            selected_request is not None
            and selected_request.vacancy_id is None
        ):
            unlinked_enquiry_count -= 1
        now = datetime.now()
        closure_reason = (
            "Vacancy filled; the landlord selected another tenant."
        )

        try:
            if (
                selected_lead is not None
                and (
                    selected_lead.vacancy_id is None
                    or (
                        selected_request is not None
                        and selected_request.vacancy_id is None
                    )
                )
            ):
                selected_lead.vacancy_id = vacancy.vacancy_id
                if selected_request is None:
                    raise VacancyStateError(
                        "The selected lead's enquiry could not be found.",
                    )
                selected_request.vacancy_id = vacancy.vacancy_id

            occupancy = Occupancy(
                vacancy_id=vacancy.vacancy_id,
                listing_id=vacancy.listing_id,
                tenant_id=changes.tenant_id,
                move_in_date=changes.move_in_date,
                monthly_rent=vacancy.monthly_rent,
                created_at=now,
                updated_at=now,
            )
            self._db.add(occupancy)
            self._db.flush()

            for request in contact_requests:
                is_selected_request = (
                    selected_lead is not None
                    and request.request_id == selected_lead.contact_request_id
                )
                if is_selected_request:
                    if request.status == "pending":
                        request.status = "approved"
                        self._contact_requests.add_history(
                            request,
                            from_status="pending",
                            to_status="approved",
                            actor_user_id=landlord_id,
                            reason="Tenant selected for occupancy.",
                            changed_at=now,
                        )
                    request.closure_reason = (
                        "Enquiry fulfilled; tenant moved into this vacancy."
                    )
                elif request.status not in {"pending", "approved"}:
                    continue
                else:
                    request.closure_reason = closure_reason
                previous_status = request.status
                request.status = "closed"
                request.closed_at = now
                history = self._contact_requests.add_history(
                    request,
                    from_status=previous_status,
                    to_status="closed",
                    actor_user_id=landlord_id,
                    reason=request.closure_reason,
                    changed_at=now,
                )
                self._notification_outbox.enqueue_enquiry_update(
                    history.history_id,
                )

            unsuccessful_count = 0
            for lead in leads:
                if selected_lead is not None and lead.lead_id == selected_lead.lead_id:
                    self._leads.add_history(
                        lead_id=lead.lead_id,
                        from_stage=lead.stage,
                        to_stage="RENTED",
                        actor_user_id=landlord_id,
                        changed_at=now,
                        note="Tenant moved into the filled vacancy.",
                    )
                    lead.stage = "RENTED"
                    lead.rented_at = now
                    lead.unsuccessful_reason = None
                    lead.updated_at = now
                    continue
                if lead.stage in {"RENTED", "UNSUCCESSFUL"}:
                    continue
                self._leads.add_history(
                    lead_id=lead.lead_id,
                    from_stage=lead.stage,
                    to_stage="UNSUCCESSFUL",
                    actor_user_id=landlord_id,
                    changed_at=now,
                    note=closure_reason,
                )
                lead.stage = "UNSUCCESSFUL"
                lead.rented_at = None
                lead.unsuccessful_reason = closure_reason
                lead.updated_at = now
                lead.billing_eligible = False
                unsuccessful_count += 1

            previous_status = vacancy.status
            vacancy.status = self.FILLED
            vacancy.completed_at = now
            vacancy.updated_at = now
            listing.availability_status = "occupied"
            listing.updated_at = now
            self._record_event(
                vacancy,
                event_type="filled",
                previous_status=previous_status,
                new_status=vacancy.status,
                actor_user_id=landlord_id,
            )
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise VacancyConflictError(
                "This vacancy was completed by another request or already has an occupancy.",
            ) from exc
        except SQLAlchemyError:
            self._db.rollback()
            raise
        except Exception:
            self._db.rollback()
            raise

        occupancy_response = OccupancyResponse.model_validate(occupancy)
        return VacancyCompletionResponse(
            vacancy=VacancyResponse.model_validate(vacancy),
            occupancy=occupancy_response,
            closed_enquiry_count=sum(
                request.status == "closed" for request in contact_requests
            ),
            unsuccessful_lead_count=unsuccessful_count,
            unlinked_enquiry_count=unlinked_enquiry_count,
        )

    def event_history(
        self,
        vacancy_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
    ) -> list[VacancyLifecycleEventResponse]:
        vacancy = self._vacancies.get_by_id(vacancy_id)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        self._require_management_permission(vacancy, actor_user_id, is_admin)
        return [
            VacancyLifecycleEventResponse(
                event_id=event.event_id,
                vacancy_id=event.vacancy_id,
                event_type=event.event_type,
                previous_status=event.previous_status,
                new_status=event.new_status,
                actor_type=event.actor_type,
                actor_user_id=event.actor_user_id,
                actor_name=actor_name,
                occurred_at=event.occurred_at,
                event_metadata=event.event_metadata,
            )
            for event, actor_name in self._vacancies.list_events(vacancy_id)
        ]

    def associate_lead(
        self,
        vacancy_id: int,
        lead_id: int,
        landlord_id: int,
    ) -> Lead:
        self._lock_vacancy_workflow(vacancy_id, landlord_id)
        vacancy = self._vacancies.get_by_id(vacancy_id, for_update=True)
        if vacancy is None:
            raise VacancyNotFoundError("Vacancy not found.")
        if vacancy.status != self.OPEN:
            raise VacancyStateError(
                "Only an open vacancy can be associated with an enquiry.",
            )
        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        if listing.landlord_id != landlord_id:
            raise VacancyForbiddenError(
                "Only the listing landlord can associate an enquiry with this vacancy.",
            )
        lead = self._leads.get_by_id(lead_id, for_update=True)
        if (
            lead is None
            or lead.listing_id != vacancy.listing_id
            or lead.landlord_id != landlord_id
        ):
            raise VacancyNotFoundError(
                "Lead does not belong to this room.",
            )
        if lead.stage in {"RENTED", "UNSUCCESSFUL"}:
            raise VacancyStateError(
                "A terminal lead cannot be associated with an active vacancy.",
            )
        if lead.dispute_status == "open":
            raise VacancyStateError(
                "Resolve the lead's open dispute before associating it with a vacancy.",
            )
        if lead.vacancy_id not in {None, vacancy.vacancy_id}:
            raise VacancyConflictError(
                "Lead is already associated with another vacancy.",
            )
        request = self._contact_requests.get_by_id(
            lead.contact_request_id,
            for_update=True,
        )
        if request is None:
            raise VacancyNotFoundError("Enquiry not found.")
        if (
            request.listing_id != lead.listing_id
            or request.tenant_id != lead.tenant_id
        ):
            raise VacancyConflictError(
                "Lead and enquiry do not reference the same room and tenant.",
            )
        if request.status not in {"pending", "approved"}:
            raise VacancyStateError(
                "Only an active enquiry can be associated with a vacancy.",
            )
        if request.vacancy_id not in {None, vacancy.vacancy_id}:
            raise VacancyConflictError(
                "Enquiry is already associated with another vacancy.",
            )
        try:
            lead.vacancy_id = vacancy.vacancy_id
            request.vacancy_id = vacancy.vacancy_id
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise
        return lead

    def history_for_listing(
        self,
        listing_id: int,
        actor_user_id: int,
        *,
        is_admin: bool = False,
    ) -> list[VacancyResponse]:
        listing = self._listings.get_by_id(listing_id)
        if listing is None:
            raise VacancyNotFoundError("Room not found.")
        if not is_admin and listing.landlord_id != actor_user_id:
            raise VacancyForbiddenError(
                "Only the listing landlord or an administrator can view vacancy history.",
            )
        return [
            VacancyResponse.model_validate(vacancy)
            for vacancy in self._vacancies.list_for_listing(listing_id)
        ]

    def summary_for_landlord(
        self,
        landlord_id: int,
    ) -> VacancySummaryResponse:
        counts = self._vacancies.count_by_status_for_landlord(landlord_id)
        return VacancySummaryResponse(
            total_vacancies=sum(counts.values()),
            upcoming=counts.get(self.UPCOMING, 0),
            open=counts.get(self.OPEN, 0),
            paused=counts.get(self.PAUSED, 0),
            filled=counts.get(self.FILLED, 0),
            cancelled=counts.get(self.CANCELLED, 0),
            expired=counts.get(self.EXPIRED, 0),
        )

    def _lock_vacancy_workflow(
        self, vacancy_id: int, landlord_id: int | None = None, *, allow_archived: bool = False,
    ) -> None:
        listing_id = select(Vacancy.listing_id).where(Vacancy.vacancy_id == vacancy_id).scalar_subquery()
        lock_listing_workflow(
            self._db, listing_id, VacancyStateError, landlord_id=landlord_id,
            allow_archived=allow_archived,
            missing=VacancyNotFoundError("Vacancy not found."),
        )

    def _require_management_permission(
        self,
        vacancy: Vacancy,
        actor_user_id: int,
        is_admin: bool,
    ) -> None:
        if is_admin:
            return
        listing = self._listings.get_by_id(vacancy.listing_id)
        if listing is None or listing.landlord_id != actor_user_id:
            raise VacancyForbiddenError(
                "Only the listing landlord or an administrator can manage this vacancy.",
            )

    def _require_editable(self, vacancy: Vacancy) -> None:
        if vacancy.status not in ACTIVE_STATUSES:
            raise VacancyStateError(
                f"A vacancy in {vacancy.status} state cannot be edited.",
            )

    @staticmethod
    def _validate_availability_date(
        availability_date: date,
        today: date | None,
    ) -> None:
        if availability_date < (today or date.today()):
            raise VacancyValidationError(
                "Availability date cannot be in the past.",
            )

    def _commit(self) -> None:
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

    def _record_event(
        self,
        vacancy: Vacancy,
        *,
        event_type: str,
        previous_status: str | None,
        new_status: str,
        actor_user_id: int | None,
        actor_type: str = "user",
        event_metadata: dict[str, object] | None = None,
        occurred_at: datetime | None = None,
        caller_owns_rollback: bool = False,
        audit_actor_role: str | None = None,
    ) -> None:
        event = VacancyLifecycleEvent(
            vacancy_id=vacancy.vacancy_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_type=actor_type,
            actor_user_id=actor_user_id,
            occurred_at=occurred_at or datetime.now(),
            event_metadata=event_metadata,
        )
        try:
            self._vacancies.add_event(event)
            changed_fields = (
                event_metadata.get("changed_fields")
                if event_metadata is not None
                else None
            )
            reason = (
                f"Changed fields: {', '.join(changed_fields)}."
                if isinstance(changed_fields, list)
                and all(isinstance(field, str) for field in changed_fields)
                else None
            )
            actor_role = audit_actor_role or (
                "system"
                if actor_user_id is None
                else actor_role_for_user(self._db, actor_user_id)
            )
            record_security_audit(
                self._db,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
                action_type=f"vacancy.{event_type}",
                resource_type="vacancy",
                resource_id=vacancy.vacancy_id,
                reason="Vacancy lifecycle reason is retained in vacancy history.",
                monitor_abuse="admin" in actor_role.split(","),
            )
            if event.event_type in {
                "opened",
                "resumed",
                "updated",
                "paused",
                "filled",
                "cancelled",
                "expired",
            }:
                self._db.flush()
                self._notification_outbox.enqueue_vacancy_lifecycle_event(
                    event,
                )
        except SQLAlchemyError:
            if not caller_owns_rollback:
                self._db.rollback()
            raise
