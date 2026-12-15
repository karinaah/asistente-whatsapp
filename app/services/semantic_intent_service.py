from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
    LLMResponseError,
)
from app.models.assistant_chat import (
    AssistantChatRequest,
)
from app.models.llm import (
    LLMMessage,
    LLMRequest,
    LLMRole,
)
from app.models.semantic_intent import (
    SemanticIntent,
    SemanticIntentResult,
)
from app.services.conversation_history_service import (
    ConversationHistoryService,
)
from app.services.llm_factory import get_llm_service
from app.services.llm_service import LLMService
from app.services.semantic_intent_prompt_service import (
    SemanticIntentPromptService,
)


class SemanticIntentService:

    MAX_MESSAGE_CHARACTERS = 4000
    MAX_RESPONSE_CHARACTERS = 1000
    MAX_OUTPUT_TOKENS = 512

    def __init__(
        self,
        llm_service: LLMService | None = None,
        history_service: ConversationHistoryService | None = None,
        prompt_service: SemanticIntentPromptService | None = None,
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
            else SemanticIntentPromptService()
        )

    def classify(
        self,
        db: Session,
        request: AssistantChatRequest,
        awaiting_remaining_minutes: bool = False,
    ) -> SemanticIntentResult:

        if request.user_id is None or request.user_id <= 0:
            raise ValueError(
                "Se requiere un usuario valido."
            )

        if not request.session_id.strip():
            raise ValueError(
                "Se requiere una sesion valida."
            )

        message = request.message.strip()

        if not message:
            return SemanticIntentResult(
                intent=SemanticIntent.clarification,
            )

        if len(message) > self.MAX_MESSAGE_CHARACTERS:
            raise LLMResponseError(
                "El mensaje excede el limite permitido."
            )

        provider = (
            settings.AURA_LLM_PROVIDER.strip().lower()
        )

        if (
            provider != "mock"
            and not settings.AURA_LLM_EXTERNAL_DATA_ENABLED
        ):
            raise LLMConfigurationError(
                "El procesamiento externo no esta habilitado."
            )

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
                content=self.prompt_service.build_system_prompt(
                    awaiting_remaining_minutes=(
                        awaiting_remaining_minutes
                    ),
                ),
            ),
            *history,
            LLMMessage(
                role=LLMRole.user,
                content=message,
            ),
        ]

        llm_request = LLMRequest(
            messages=messages,
            max_output_tokens=min(
                self.MAX_OUTPUT_TOKENS,
                settings.AURA_LLM_MAX_OUTPUT_TOKENS,
            ),
        )

        response = llm_service.generate(
            request=llm_request,
        )

        if (
            response.finish_reason is not None
            and response.finish_reason != "stop"
        ):
            raise LLMResponseError(
                "La clasificacion no finalizo correctamente."
            )

        content = response.content.strip()

        if len(content) > self.MAX_RESPONSE_CHARACTERS:
            raise LLMResponseError(
                "La clasificacion excede el limite permitido."
            )

        try:
            result = SemanticIntentResult.model_validate_json(
                content
            )

        except ValidationError:
            raise LLMResponseError(
                "El LLM devolvio una clasificacion invalida."
            ) from None

        if (
            result.intent == SemanticIntent.remaining_minutes
            and not awaiting_remaining_minutes
        ):
            return SemanticIntentResult(
                intent=SemanticIntent.clarification,
            )

        return result