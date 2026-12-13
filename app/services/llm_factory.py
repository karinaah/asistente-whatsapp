from app.config.settings import settings

from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
)
from app.services.groq_llm_service import (
    GroqLLMService,
)
from app.services.llm_service import LLMService
from app.services.mock_llm_service import (
    MockLLMService,
)


def get_llm_service() -> LLMService:

    provider = settings.AURA_LLM_PROVIDER.strip().lower()

    if provider == "mock":
        return MockLLMService()

    if provider == "groq":
        return GroqLLMService(
            api_key=settings.GROQ_API_KEY or "",
            model=settings.AURA_LLM_MODEL,
            timeout_seconds=settings.AURA_LLM_TIMEOUT_SECONDS,
            max_output_tokens=settings.AURA_LLM_MAX_OUTPUT_TOKENS,
        )

    raise LLMConfigurationError(
        "El proveedor LLM configurado no está soportado."
    )