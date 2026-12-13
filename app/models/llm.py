from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class LLMRole(str, Enum):
    system = "system"
    user = "user"
    assistant = "assistant"


class LLMMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: LLMRole
    content: str = Field(
        min_length=1,
        max_length=20000,
    )


class LLMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[LLMMessage] = Field(
        min_length=1,
        max_length=50,
    )

    max_output_tokens: int = Field(
        default=1024,
        ge=64,
        le=4096,
    )


class LLMUsage(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class LLMResponse(BaseModel):
    content: str = Field(min_length=1)

    provider: str
    model: str

    finish_reason: str | None = None

    usage: LLMUsage | None = None

    latency_seconds: float = Field(
        default=0.0,
        ge=0,
    )