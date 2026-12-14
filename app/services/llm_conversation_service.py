from sqlalchemy.orm import Session

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
    LLMServiceError,
)
from app.models.assistant_chat import (
    AssistantChatRequest,
    AssistantChatResponse,
)
from app.models.llm import (
    LLMMessage,
    LLMRequest,
    LLMRole,
)
from app.services.assistant_prompt_service import (
    AssistantPromptService,
)
from app.services.conversation_history_service import (
    ConversationHistoryService,
)
from app.services.llm_factory import get_llm_service
from app.services.llm_service import LLMService


class LLMConversationService:

    MAX_USER_MESSAGE_CHARACTERS = 4000

    def __init__(
        self,
        llm_service: LLMService | None = None,
        history_service: ConversationHistoryService | None = None,
        prompt_service: AssistantPromptService | None = None,
    ) -> None:

        self.llm_service = llm_service

        self.history_service = (
            history_service
            if history_service is not None
            else ConversationHistoryService()
        )

        self.prompt_service = (
            prompt_service
            if prompt_service is not None
            else AssistantPromptService()
        )

    def chat(
        self,
        db: Session,
        request: AssistantChatRequest,
    ) -> AssistantChatResponse:

        if request.user_id is None or request.user_id <= 0:
            raise ValueError(
                "Se requiere un usuario válido."
            )

        if not request.session_id.strip():
            raise ValueError(
                "Se requiere una sesión válida."
            )

        message = request.message.strip()

        if not message:
            return AssistantChatResponse(
                answer="¿En qué puedo ayudarte?"
            )

        if len(message) > self.MAX_USER_MESSAGE_CHARACTERS:
            return AssistantChatResponse(
                answer=(
                    "Tu mensaje es demasiado extenso. "
                    "¿Podrías dividirlo en partes más pequeñas?"
                )
            )

        provider = settings.AURA_LLM_PROVIDER.strip().lower()

        if provider != "mock":
            if not settings.AURA_LLM_EXTERNAL_DATA_ENABLED:
                return AssistantChatResponse(
                    answer=(
                        "El procesamiento mediante un modelo "
                        "externo no está habilitado."
                    )
                )

        try:
            llm_service = (
                self.llm_service
                if self.llm_service is not None
                else get_llm_service()
            )

            history = self.history_service.get_recent_messages(
                db=db,
                session_id=request.session_id,
                user_id=request.user_id,
            )

            messages = [
                LLMMessage(
                    role=LLMRole.system,
                    content=self.prompt_service.build_system_prompt(),
                ),
                *history,
                LLMMessage(
                    role=LLMRole.user,
                    content=message,
                ),
            ]

            llm_request = LLMRequest(
                messages=messages,
                max_output_tokens=(
                    settings.AURA_LLM_MAX_OUTPUT_TOKENS
                ),
            )

            response = llm_service.generate(
                request=llm_request,
            )

            return AssistantChatResponse(
                answer=response.content,
            )

        except LLMConfigurationError:
            return AssistantChatResponse(
                answer=(
                    "El servicio conversacional todavía "
                    "no está configurado correctamente."
                )
            )

        except LLMServiceError:
            return AssistantChatResponse(
                answer=(
                    "No pude generar una respuesta en este "
                    "momento. Inténtalo nuevamente más tarde."
                )
            )