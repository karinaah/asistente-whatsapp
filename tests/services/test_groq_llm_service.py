from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    RateLimitError,
)

from app.exceptions.ai_exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.models.llm import LLMMessage, LLMRequest
from app.services.groq_llm_service import GroqLLMService


@pytest.fixture
def service(monkeypatch):

    client = MagicMock()

    monkeypatch.setattr(
        "app.services.groq_llm_service.OpenAI",
        lambda **kwargs: client,
    )

    return GroqLLMService(
        api_key="test-key",
        model="openai/gpt-oss-120b",
    )


@pytest.fixture
def request_data():

    return LLMRequest(
        messages=[
            LLMMessage(
                role="system",
                content="Eres AURA",
            ),
            LLMMessage(
                role="user",
                content="Hola",
            ),
        ]
    )


def build_response(
    content="Hola, soy AURA.",
    finish_reason="stop",
):

    return SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=content,
                ),
                finish_reason=finish_reason,
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
        ),
    )


def test_generate_success(service, request_data):

    service.client.chat.completions.create.return_value = (
        build_response()
    )

    response = service.generate(request_data)

    assert response.content == "Hola, soy AURA."
    assert response.provider == "groq"
    assert response.model == "openai/gpt-oss-120b"
    assert response.finish_reason == "stop"
    assert response.usage.input_tokens == 100
    assert response.usage.output_tokens == 50
    assert response.usage.total_tokens == 150
    assert response.latency_seconds >= 0


def test_generate_sends_correct_messages(
    service,
    request_data,
):

    service.client.chat.completions.create.return_value = (
        build_response()
    )

    service.generate(request_data)

    service.client.chat.completions.create.assert_called_once_with(
        model="openai/gpt-oss-120b",
        messages=[
            {
                "role": "system",
                "content": "Eres AURA",
            },
            {
                "role": "user",
                "content": "Hola",
            },
        ],
        max_completion_tokens=1024,
    )


def test_generate_respects_global_token_limit(
    service,
    request_data,
):

    request_data.max_output_tokens = 2048

    service.client.chat.completions.create.return_value = (
        build_response()
    )

    service.generate(request_data)

    kwargs = (
        service.client.chat.completions.create
        .call_args.kwargs
    )

    assert kwargs["max_completion_tokens"] == 1024


def test_generate_respects_request_token_limit(
    service,
    request_data,
):

    request_data.max_output_tokens = 256

    service.client.chat.completions.create.return_value = (
        build_response()
    )

    service.generate(request_data)

    kwargs = (
        service.client.chat.completions.create
        .call_args.kwargs
    )

    assert kwargs["max_completion_tokens"] == 256


@pytest.mark.parametrize(
    "content",
    [None, "", "   "],
)
def test_generate_rejects_empty_response(
    service,
    request_data,
    content,
):

    service.client.chat.completions.create.return_value = (
        build_response(content=content)
    )

    with pytest.raises(LLMResponseError):
        service.generate(request_data)


def test_generate_rejects_missing_choices(
    service,
    request_data,
):

    response = build_response()
    response.choices = []

    service.client.chat.completions.create.return_value = (
        response
    )

    with pytest.raises(LLMResponseError):
        service.generate(request_data)


def test_generate_rejects_truncated_response(
    service,
    request_data,
):

    service.client.chat.completions.create.return_value = (
        build_response(finish_reason="length")
    )

    with pytest.raises(LLMResponseError):
        service.generate(request_data)


def test_generate_without_usage(
    service,
    request_data,
):

    response = build_response()
    response.usage = None

    service.client.chat.completions.create.return_value = (
        response
    )

    result = service.generate(request_data)

    assert result.usage is None


def test_connection_error(service, request_data):

    http_request = httpx.Request(
        "POST",
        "https://example.invalid",
    )

    service.client.chat.completions.create.side_effect = (
        APIConnectionError(request=http_request)
    )

    with pytest.raises(LLMConnectionError):
        service.generate(request_data)


def test_timeout_error(service, request_data):

    http_request = httpx.Request(
        "POST",
        "https://example.invalid",
    )

    service.client.chat.completions.create.side_effect = (
        APITimeoutError(request=http_request)
    )

    with pytest.raises(LLMTimeoutError):
        service.generate(request_data)


def test_authentication_error(service, request_data):

    http_response = httpx.Response(
        401,
        request=httpx.Request(
            "POST",
            "https://example.invalid",
        ),
    )

    service.client.chat.completions.create.side_effect = (
        AuthenticationError(
            "Unauthorized",
            response=http_response,
            body=None,
        )
    )

    with pytest.raises(LLMAuthenticationError):
        service.generate(request_data)


def test_rate_limit_error(service, request_data):

    http_response = httpx.Response(
        429,
        request=httpx.Request(
            "POST",
            "https://example.invalid",
        ),
    )

    service.client.chat.completions.create.side_effect = (
        RateLimitError(
            "Rate limit",
            response=http_response,
            body=None,
        )
    )

    with pytest.raises(LLMRateLimitError):
        service.generate(request_data)


@pytest.mark.parametrize(
    "api_key, model, timeout, max_tokens",
    [
        ("", "model", 30, 1024),
        ("key", "", 30, 1024),
        ("key", "model", 0, 1024),
        ("key", "model", -1, 1024),
        ("key", "model", float("nan"), 1024),
        ("key", "model", 30, 10),
        ("key", "model", 30, 5000),
    ],
)
def test_invalid_configuration(
    api_key,
    model,
    timeout,
    max_tokens,
):

    with pytest.raises(LLMConfigurationError):
        GroqLLMService(
            api_key=api_key,
            model=model,
            timeout_seconds=timeout,
            max_output_tokens=max_tokens,
        )