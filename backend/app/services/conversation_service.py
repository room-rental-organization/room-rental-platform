from datetime import datetime
import re

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.whatsapp_privacy import contains_phone_number, redact_phone_numbers
from app.models.conversation import Conversation, Message
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.conversation import ConversationSummary, ConversationSummaryPage
from app.services.security_audit_service import record_security_audit


class ConversationNotFoundError(Exception):
    pass


class ConversationMessagePermissionError(Exception):
    pass


_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_ADDRESS_LIKE = re.compile(r"\b\d{1,6}\s+[a-z][\w -]{0,40}\b|[+-]?\d{1,3}\.\d{3,}\s*[,/]\s*[+-]?\d{1,3}\.\d{3,}", re.I)


def _safe_summary_text(value: str | None, advertised_address: str | None = None) -> str | None:
    if not value:
        return None
    text = _EMAIL.sub("[contact removed]", redact_phone_numbers(value))
    if advertised_address:
        text = re.sub(re.escape(advertised_address), "[location removed]", text, flags=re.I)
    if _ADDRESS_LIKE.search(text):
        return None
    return " ".join(text.split())[:120] or None


class ConversationService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._conversations = ConversationRepository(db)

    def list_for_user(self, user_id: int) -> list[Conversation]:
        return self._conversations.list_for_participant(user_id)

    def summaries(self, user_id: int, limit: int, before: int | None, conversation_id: int | None) -> ConversationSummaryPage:
        rows = self._conversations.summaries(user_id, limit, before, conversation_id)
        return ConversationSummaryPage(
            items=[ConversationSummary(
                conversation_id=row["conversation_id"], contact_request_id=row["contact_request_id"],
                created_at=row["created_at"], latest_activity_at=row["latest_at"] or row["created_at"],
                counterpart_name=_safe_summary_text((row["counterpart"] or "").split(" ", 1)[0]),
                accommodation_title=_safe_summary_text(row["title"], row["advertised_address"]),
                latest_preview=_safe_summary_text(row["recent_content"], row["advertised_address"]),
                unread=row["unread"],
            ) for row in rows[:limit]],
            next_cursor=rows[limit - 1]["conversation_id"] if len(rows) > limit else None,
        )

    def list_messages(
        self,
        conversation_id: int,
        user_id: int,
    ) -> list[Message]:
        self._require_participant(conversation_id, user_id)
        return self._conversations.list_messages(conversation_id)

    def send_message(
        self,
        conversation_id: int,
        sender_id: int,
        content: str,
    ) -> Message:
        self._require_participant(conversation_id, sender_id)
        normalized_content = content.strip()
        if not normalized_content or len(normalized_content) > 4000:
            raise ValueError("Message content must be between 1 and 4000 characters.")
        if contains_phone_number(normalized_content):
            try:
                record_security_audit(
                    self._db,
                    actor_user_id=sender_id,
                    actor_role="user",
                    action_type="conversation.contact_share_blocked",
                    resource_type="conversation",
                    resource_id=conversation_id,
                    outcome="denied",
                    reason="A message was blocked by the contact privacy rule.",
                    monitor_abuse=True,
                )
                self._db.commit()
            except SQLAlchemyError:
                self._db.rollback()
                raise
            raise ValueError("Phone numbers cannot be shared in messages.")

        message = Message(
            conversation_id=conversation_id,
            sender_id=sender_id,
            content=normalized_content,
            status="sent",
        )
        try:
            self._conversations.add_message(message)
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return message

    def mark_message_read(
        self,
        conversation_id: int,
        message_id: int,
        user_id: int,
    ) -> Message:
        self._require_participant(conversation_id, user_id)
        message = self._conversations.get_message(conversation_id, message_id)
        if message is None:
            raise ConversationNotFoundError("Message not found.")
        if message.sender_id == user_id:
            raise ConversationMessagePermissionError(
                "You cannot mark your own message as read.",
            )

        if message.status == "read":
            return message

        message.status = "read"
        message.read_at = datetime.now()
        try:
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            raise

        return message

    def _require_participant(
        self,
        conversation_id: int,
        user_id: int,
    ) -> Conversation:
        conversation = self._conversations.get_for_participant(
            conversation_id,
            user_id,
        )
        if conversation is None:
            raise ConversationNotFoundError("Conversation not found.")
        return conversation
