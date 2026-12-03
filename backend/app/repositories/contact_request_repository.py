from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation
from app.models.contact_request import ContactRequest, ContactRequestHistory
from app.models.listing import Listing
from app.models.user import User


class ContactRequestRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def dashboard_rows(self, landlord_id: int):
        return self._db.execute(select(
            ContactRequest.listing_id, ContactRequest.status, ContactRequest.requested_at,
        ).join(Listing, Listing.listing_id == ContactRequest.listing_id)
          .where(Listing.landlord_id == landlord_id)).all()

    def add(self, contact_request: ContactRequest) -> ContactRequest:
        self._db.add(contact_request)
        self._db.flush()
        return contact_request

    def add_history(
        self,
        request: ContactRequest,
        *,
        from_status: str | None,
        to_status: str,
        actor_user_id: int | None,
        reason: str | None = None,
        changed_at: datetime | None = None,
    ) -> ContactRequestHistory:
        history = ContactRequestHistory(
            request_id=request.request_id,
            from_status=from_status,
            to_status=to_status,
            actor_user_id=actor_user_id,
            reason=reason,
            changed_at=changed_at or datetime.now(),
        )
        self._db.add(history)
        self._db.flush()
        return history

    def list_for_vacancy(
        self,
        vacancy_id: int,
        *,
        for_update: bool = False,
    ) -> list[ContactRequest]:
        statement = (
            select(ContactRequest)
            .where(
                ContactRequest.vacancy_id == vacancy_id,
                ContactRequest.status.in_(("pending", "approved")),
            )
            .order_by(ContactRequest.requested_at, ContactRequest.request_id)
        )
        if for_update:
            statement = statement.with_for_update()
        return list(self._db.scalars(statement).all())

    def get_by_id(self, request_id: int, *, for_update: bool = False) -> ContactRequest | None:
        statement = select(ContactRequest).where(
            ContactRequest.request_id == request_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._db.scalar(statement)

    def count_unlinked_active_for_listing(self, listing_id: int) -> int:
        from sqlalchemy import func

        statement = select(func.count(ContactRequest.request_id)).where(
            ContactRequest.listing_id == listing_id,
            ContactRequest.vacancy_id.is_(None),
            ContactRequest.status.in_(("pending", "approved")),
        )
        return int(self._db.scalar(statement) or 0)

    def get_pending_for_tenant_listing(
        self,
        tenant_id: int,
        listing_id: int,
    ) -> ContactRequest | None:
        statement = select(ContactRequest).where(
            ContactRequest.tenant_id == tenant_id,
            ContactRequest.listing_id == listing_id,
            ContactRequest.status == "pending",
        )
        return self._db.scalar(statement)

    def list_for_tenant(self, tenant_id: int) -> list[ContactRequest]:
        statement = (
            select(ContactRequest)
            .where(ContactRequest.tenant_id == tenant_id)
            .order_by(
                ContactRequest.requested_at.desc(),
                ContactRequest.request_id.desc(),
            )
        )
        return list(self._db.scalars(statement).all())

    def list_for_landlord(self, landlord_id: int) -> list[ContactRequest]:
        statement = (
            select(ContactRequest)
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .where(Listing.landlord_id == landlord_id)
            .order_by(
                ContactRequest.requested_at.desc(),
                ContactRequest.request_id.desc(),
            )
        )
        return list(self._db.scalars(statement).all())

    def list_for_landlord_with_details(
        self,
        landlord_id: int,
    ) -> list[tuple[ContactRequest, str, str, str, int | None]]:
        statement = (
            select(
                ContactRequest,
                Listing.title,
                Listing.address,
                User.full_name,
                Conversation.conversation_id,
            )
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .join(User, User.user_id == ContactRequest.tenant_id)
            .outerjoin(
                Conversation,
                Conversation.contact_request_id == ContactRequest.request_id,
            )
            .where(Listing.landlord_id == landlord_id)
            .order_by(
                ContactRequest.requested_at.desc(),
                ContactRequest.request_id.desc(),
            )
        )
        return list(self._db.execute(statement).all())

    def get_with_listing_landlord(
        self,
        request_id: int,
    ) -> tuple[ContactRequest, int] | None:
        statement = (
            select(ContactRequest, Listing.landlord_id)
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .where(ContactRequest.request_id == request_id)
        )
        result = self._db.execute(statement).one_or_none()
        if result is None:
            return None

        contact_request, landlord_id = result
        return contact_request, landlord_id
