from app.models.llm import (
    LLMRequest,
    LLMResponse,
    LLMRole,
    LLMUsage,
)


class MockLLMService:

    def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:

        last_user_message = next(
            (
                message.content
                for message in reversed(request.messages)
                if message.role == LLMRole.user
            ),
            None,
        )

        if last_user_message is None:
            content = (
                "No encontré un mensaje del usuario."
            )
        else:
            content = (
                "Respuesta simulada de AURA."
            )

        return LLMResponse(
            content=content,
            provider="mock",
            model="mock-llm",
            finish_reason="stop",
            usage=LLMUsage(
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
            ),
            latency_seconds=0.0,
        )