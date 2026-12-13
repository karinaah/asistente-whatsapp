import pytest

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
)
from app.services.groq_llm_service import GroqLLMService
from app.services.llm_factory import get_llm_service
from app.services.mock_llm_service import MockLLMService


def test_factory_returns_mock(monkeypatch):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "mock",
    )

    monkeypatch.setattr(
        settings,
        "GROQ_API_KEY",
        None,
    )

    assert isinstance(
        get_llm_service(),
        MockLLMService,
    )


def test_factory_returns_groq(monkeypatch):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "groq",
    )

    monkeypatch.setattr(
        settings,
        "GROQ_API_KEY",
        "test-api-key",
    )

    monkeypatch.setattr(
        settings,
        "AURA_LLM_MODEL",
        "openai/gpt-oss-120b",
    )

    service = get_llm_service()

    assert isinstance(service, GroqLLMService)
    assert service.model == "openai/gpt-oss-120b"


def test_factory_rejects_unknown_provider(monkeypatch):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "unknown",
    )

    with pytest.raises(LLMConfigurationError):
        get_llm_service()


def test_factory_rejects_missing_groq_key(monkeypatch):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "groq",
    )

    monkeypatch.setattr(
        settings,
        "GROQ_API_KEY",
        None,
    )

    with pytest.raises(LLMConfigurationError):
        get_llm_service()