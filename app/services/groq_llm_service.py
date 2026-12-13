import math
import time

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

from app.exceptions.ai_exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMRateLimitError,
    LLMResponseError,
    LLMServiceError,
    LLMTimeoutError,
)
from app.models.llm import (
    LLMRequest,
    LLMResponse,
    LLMUsage,
)


class GroqLLMService:

    BASE_URL = "https://api.groq.com/openai/v1"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
        max_output_tokens: int = 1024,
    ) -> None:

        if not api_key or not api_key.strip():
            raise LLMConfigurationError(
                "GROQ_API_KEY no está configurada."
            )

        if not model or not model.strip():
            raise LLMConfigurationError(
                "El modelo de Groq no está configurado."
            )

        if (
            not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise LLMConfigurationError(
                "El timeout debe ser mayor que cero y finito."
            )

        if not 64 <= max_output_tokens <= 4096:
            raise LLMConfigurationError(
                "El límite de tokens debe estar entre 64 y 4096."
            )

        self.model = model.strip()
        self.max_output_tokens = max_output_tokens

        self.client = OpenAI(
            api_key=api_key.strip(),
            base_url=self.BASE_URL,
            timeout=timeout_seconds,
            max_retries=0,
        )

    def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:

        start = time.perf_counter()

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": message.role.value,
                        "content": message.content,
                    }
                    for message in request.messages
                ],
                max_completion_tokens=min(
                    request.max_output_tokens,
                    self.max_output_tokens,
                ),
            )

        except AuthenticationError:
            raise LLMAuthenticationError(
                "La autenticación con Groq ha fallado."
            ) from None

        except RateLimitError:
            raise LLMRateLimitError(
                "Se alcanzó un límite de uso de Groq."
            ) from None

        except APITimeoutError:
            raise LLMTimeoutError(
                "Groq excedió el tiempo máximo de respuesta."
            ) from None

        except APIConnectionError:
            raise LLMConnectionError(
                "No fue posible conectar con Groq."
            ) from None

        except APIError:
            raise LLMServiceError(
                "Groq no pudo procesar la solicitud."
            ) from None

        elapsed = time.perf_counter() - start

        if not response.choices:
            raise LLMResponseError(
                "Groq no devolvió ninguna respuesta."
            )

        choice = response.choices[0]

        if choice.finish_reason != "stop":
            raise LLMResponseError(
                "Groq no finalizó correctamente la respuesta."
            )

        content = choice.message.content

        if not content or not content.strip():
            raise LLMResponseError(
                "Groq devolvió una respuesta vacía."
            )

        usage = None

        if response.usage is not None:
            usage = LLMUsage(
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
            )

        return LLMResponse(
            content=content.strip(),
            provider="groq",
            model=response.model or self.model,
            finish_reason=choice.finish_reason,
            usage=usage,
            latency_seconds=elapsed,
        )