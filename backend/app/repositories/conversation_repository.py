from sqlalchemy import case, func, select
from sqlalchemy.orm import aliased
from sqlalchemy.orm import Session

from app.models.conversation import (
    Conversation,
    ConversationParticipant,
    Message,
)
from app.models.contact_request import ContactRequest
from app.models.listing import Listing
from app.models.user import User


class ConversationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create_for_contact_request(
        self,
        contact_request_id: int,
        tenant_id: int,
        landlord_id: int,
    ) -> Conversation:
        conversation = Conversation(contact_request_id=contact_request_id)
        self._db.add(conversation)
        self._db.flush()
        conversation.participants.extend(
            [
                ConversationParticipant(user_id=tenant_id),
                ConversationParticipant(user_id=landlord_id),
            ]
        )
        self._db.flush()
        return conversation

    def list_for_participant(self, user_id: int) -> list[Conversation]:
        statement = (
            select(Conversation)
            .join(
                ConversationParticipant,
                ConversationParticipant.conversation_id
                == Conversation.conversation_id,
            )
            .where(ConversationParticipant.user_id == user_id)
            .order_by(
                Conversation.created_at.desc(),
                Conversation.conversation_id.desc(),
            )
        )
        return list(self._db.scalars(statement).all())

    def summaries(self, user_id: int, limit: int, before: int | None, conversation_id: int | None):
        teammate = aliased(ConversationParticipant)
        counterpart = (
            select(case((func.count(teammate.user_id) == 1, func.max(User.full_name)), else_=None))
            .select_from(teammate)
            .outerjoin(User, (User.user_id == teammate.user_id) & User.is_suspended.is_(False))
            .where(teammate.conversation_id == Conversation.conversation_id, teammate.user_id != user_id)
            .correlate(Conversation).scalar_subquery()
        )
        latest_message = (
            select(Message.message_id).where(Message.conversation_id == Conversation.conversation_id)
            .order_by(Message.sent_at.desc(), Message.message_id.desc()).limit(1)
            .correlate(Conversation).scalar_subquery()
        )
        unread = select(Message.message_id).where(
            Message.conversation_id == Conversation.conversation_id, Message.sender_id != user_id, Message.status == "sent",
        ).correlate(Conversation).exists()
        permitted = (
            select(Conversation.conversation_id)
            .join(ConversationParticipant, ConversationParticipant.conversation_id == Conversation.conversation_id)
            .where(ConversationParticipant.user_id == user_id)
        )
        if before is not None:
            permitted = permitted.where(Conversation.conversation_id < before)
        if conversation_id is not None:
            permitted = permitted.where(Conversation.conversation_id == conversation_id)
        window = permitted.order_by(Conversation.conversation_id.desc()).limit(limit + 1).subquery()
        statement = (
            select(Conversation.conversation_id, Conversation.contact_request_id, Conversation.created_at,
                   counterpart.label("counterpart"), Listing.title.label("title"), Listing.address.label("advertised_address"),
                   Message.content.label("recent_content"), Message.sent_at.label("latest_at"), unread.label("unread"))
            .join(window, window.c.conversation_id == Conversation.conversation_id)
            .outerjoin(ContactRequest, ContactRequest.request_id == Conversation.contact_request_id)
            .outerjoin(Listing, (Listing.listing_id == ContactRequest.listing_id)
                       & ((Listing.landlord_id == user_id) | (ContactRequest.tenant_id == user_id))
                       & (Listing.status != "removed"))
            .outerjoin(Message, Message.message_id == latest_message)
            .order_by(Conversation.conversation_id.desc())
        )
        return self._db.execute(statement).mappings().all()

    def count_open_for_landlord(self, landlord_id: int) -> int:
        statement = (
            select(func.count(Conversation.conversation_id))
            .join(
                ContactRequest,
                ContactRequest.request_id == Conversation.contact_request_id,
            )
            .join(Listing, Listing.listing_id == ContactRequest.listing_id)
            .where(
                Listing.landlord_id == landlord_id,
                ContactRequest.status.in_(("pending", "approved")),
            )
        )
        return int(self._db.scalar(statement) or 0)

    def get_for_participant(
        self,
        conversation_id: int,
        user_id: int,
    ) -> Conversation | None:
        statement = (
            select(Conversation)
            .join(
                ConversationParticipant,
                ConversationParticipant.conversation_id
                == Conversation.conversation_id,
            )
            .where(
                Conversation.conversation_id == conversation_id,
                ConversationParticipant.user_id == user_id,
            )
        )
        return self._db.scalar(statement)

    def list_messages(self, conversation_id: int) -> list[Message]:
        statement = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.sent_at, Message.message_id)
        )
        return list(self._db.scalars(statement).all())

    def get_message(
        self,
        conversation_id: int,
        message_id: int,
    ) -> Message | None:
        statement = select(Message).where(
            Message.conversation_id == conversation_id,
            Message.message_id == message_id,
        )
        return self._db.scalar(statement)

    def add_message(self, message: Message) -> Message:
        self._db.add(message)
        self._db.flush()
        return message
