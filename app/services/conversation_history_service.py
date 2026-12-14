from sqlalchemy.orm import Session

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
)
from app.models.llm import LLMMessage, LLMRole
from app.repositories.conversation_message_repository import (
    ConversationMessageRepository,
)


class ConversationHistoryService:

    MAX_MESSAGE_CHARACTERS = 4000
    MAX_HISTORY_CHARACTERS = 16000

    def __init__(
        self,
        repository: ConversationMessageRepository | None = None,
        max_messages: int | None = None,
    ) -> None:

        self.repository = (
            repository
            if repository is not None
            else ConversationMessageRepository()
        )

        self.max_messages = (
            max_messages
            if max_messages is not None
            else settings.AURA_LLM_MAX_HISTORY_MESSAGES
        )

        if not 1 <= self.max_messages <= 48:
            raise LLMConfigurationError(
                "El límite de historial debe estar entre 1 y 48."
            )

    def get_recent_messages(
        self,
        db: Session,
        session_id: str,
        user_id: int,
    ) -> list[LLMMessage]:

        if user_id is None or user_id <= 0:
            raise ValueError(
                "Se requiere un usuario válido."
            )

        if not session_id or not session_id.strip():
            raise ValueError(
                "Se requiere una sesión válida."
            )

        records = self.repository.get_recent_by_session(
            db=db,
            session_id=session_id,
            user_id=user_id,
            limit=self.max_messages,
        )

        messages = []
        remaining_characters = self.MAX_HISTORY_CHARACTERS

        for record in reversed(records):

            if record.role not in {
                LLMRole.user.value,
                LLMRole.assistant.value,
            }:
                continue

            content = record.content.strip()

            if not content:
                continue

            allowed_characters = min(
                self.MAX_MESSAGE_CHARACTERS,
                remaining_characters,
            )

            if allowed_characters <= 0:
                break

            content = content[:allowed_characters]

            messages.append(
                LLMMessage(
                    role=record.role,
                    content=content,
                )
            )

            remaining_characters -= len(content)

        return list(reversed(messages))