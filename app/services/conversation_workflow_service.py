from sqlalchemy.orm import Session

from app.models.assistant_chat import (
    AssistantChatRequest,
    AssistantChatResponse,
)
from app.repositories.conversation_message_repository import (
    ConversationMessageRepository,
)
from app.services.assistant_chat_service import (
    AssistantChatService,
)


class ConversationWorkflowService:

    def __init__(
        self,
        assistant_chat_service: AssistantChatService | None = None,
        message_repository: ConversationMessageRepository | None = None,
    ) -> None:

        self.assistant_chat_service = (
            assistant_chat_service
            if assistant_chat_service is not None
            else AssistantChatService()
        )

        self.message_repository = (
            message_repository
            if message_repository is not None
            else ConversationMessageRepository()
        )

    def chat(
        self,
        db: Session,
        request: AssistantChatRequest,
    ) -> AssistantChatResponse:

        if request.user_id is None or request.user_id <= 0:
            raise ValueError(
                "La conversación requiere un usuario válido."
            )

        if not request.session_id.strip():
            raise ValueError(
                "La conversación requiere una sesión válida."
            )

        response = self.assistant_chat_service.chat(
            db=db,
            request=request,
        )

        self.message_repository.add_exchange(
            db=db,
            session_id=request.session_id,
            user_id=request.user_id,
            user_content=request.message,
            assistant_content=response.answer,
        )

        return response