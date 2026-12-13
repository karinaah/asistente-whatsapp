from typing import Protocol

from app.models.llm import (
    LLMRequest,
    LLMResponse,
)


class LLMService(Protocol):

    def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        ...