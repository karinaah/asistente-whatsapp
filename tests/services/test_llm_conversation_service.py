from unittest.mock import MagicMock

import pytest

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMConnectionError,
    LLMTimeoutError,
    LLMAuthenticationError,
    LLMResponseError,
)
from app.models.assistant_chat import AssistantChatRequest
from app.models.llm import (
    LLMMessage,
    LLMRole,
    LLMResponse,
)
from app.services.llm_conversation_service import (
    LLMConversationService,
)


@pytest.fixture
def llm():

    service = MagicMock()

    service.generate.return_value = LLMResponse(
        content="Podemos organizar tus actividades.",
        provider="mock",
        model="mock-llm",
    )

    return service


@pytest.fixture
def history():

    service = MagicMock()

    service.get_recent_messages.return_value = []

    return service


@pytest.fixture
def conversation(llm, history):

    return LLMConversationService(
        llm_service=llm,
        history_service=history,
    )


@pytest.fixture
def chat_request():

    return AssistantChatRequest(
        message="Hola AURA",
        session_id="session-1",
        user_id=1,
    )


def test_returns_llm_response(
    conversation,
    chat_request,
):

    response = conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert response.answer == (
        "Podemos organizar tus actividades."
    )


def test_builds_system_and_user_messages(
    conversation,
    llm,
    chat_request,
):

    conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert len(request.messages) == 2

    assert request.messages[0].role == LLMRole.system
    assert request.messages[1].role == LLMRole.user
    assert request.messages[1].content == "Hola AURA"


def test_includes_history_in_correct_order(
    conversation,
    llm,
    history,
    chat_request,
):

    history.get_recent_messages.return_value = [
        LLMMessage(
            role=LLMRole.user,
            content="Tengo dos horas disponibles.",
        ),
        LLMMessage(
            role=LLMRole.assistant,
            content="¿Qué quieres priorizar?",
        ),
    ]

    conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert len(request.messages) == 4

    assert [message.role for message in request.messages] == [
        LLMRole.system,
        LLMRole.user,
        LLMRole.assistant,
        LLMRole.user,
    ]

    assert request.messages[1].content == (
        "Tengo dos horas disponibles."
    )

    assert request.messages[-1].content == "Hola AURA"


def test_history_is_scoped_to_user_and_session(
    conversation,
    history,
    chat_request,
):

    db = MagicMock()

    conversation.chat(
        db=db,
        request=chat_request,
    )

    history.get_recent_messages.assert_called_once_with(
        db=db,
        session_id="session-1",
        user_id=1,
    )


def test_current_message_is_added_once(
    conversation,
    llm,
    chat_request,
):

    conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert sum(
        message.content == "Hola AURA"
        for message in request.messages
    ) == 1


def test_uses_configured_output_limit(
    conversation,
    llm,
    chat_request,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_MAX_OUTPUT_TOKENS",
        256,
    )

    conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert request.max_output_tokens == 256


def test_blank_message_does_not_call_llm(
    conversation,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"message": "   "}
    )

    response = conversation.chat(
        db=MagicMock(),
        request=request,
    )

    assert response.answer
    llm.generate.assert_not_called()


def test_long_message_does_not_call_llm(
    conversation,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"message": "a" * 4001}
    )

    response = conversation.chat(
        db=MagicMock(),
        request=request,
    )

    assert "demasiado extenso" in response.answer
    llm.generate.assert_not_called()


@pytest.mark.parametrize("user_id", [None, 0, -1])
def test_rejects_invalid_user(
    conversation,
    llm,
    chat_request,
    user_id,
):

    request = chat_request.model_copy(
        update={"user_id": user_id}
    )

    with pytest.raises(ValueError):
        conversation.chat(
            db=MagicMock(),
            request=request,
        )

    llm.generate.assert_not_called()


def test_rejects_blank_session(
    conversation,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"session_id": "   "}
    )

    with pytest.raises(ValueError):
        conversation.chat(
            db=MagicMock(),
            request=request,
        )

    llm.generate.assert_not_called()


def test_external_provider_is_blocked_by_default(
    conversation,
    llm,
    history,
    chat_request,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "groq",
    )

    monkeypatch.setattr(
        settings,
        "AURA_LLM_EXTERNAL_DATA_ENABLED",
        False,
    )

    response = conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "no está habilitado" in response.answer

    llm.generate.assert_not_called()
    history.get_recent_messages.assert_not_called()


def test_external_provider_requires_explicit_enablement(
    conversation,
    llm,
    chat_request,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_PROVIDER",
        "groq",
    )

    monkeypatch.setattr(
        settings,
        "AURA_LLM_EXTERNAL_DATA_ENABLED",
        True,
    )

    conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    llm.generate.assert_called_once()


@pytest.mark.parametrize(
    "error_class",
    [
        LLMRateLimitError,
        LLMConnectionError,
        LLMTimeoutError,
        LLMAuthenticationError,
        LLMResponseError,
    ],
)
def test_handles_llm_errors_without_exposing_details(
    conversation,
    llm,
    chat_request,
    error_class,
):

    llm.generate.side_effect = error_class(
        "Sensitive internal error"
    )

    response = conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "No pude generar" in response.answer

    assert "Sensitive internal error" not in response.answer


def test_handles_configuration_error(
    conversation,
    llm,
    chat_request,
):

    llm.generate.side_effect = LLMConfigurationError(
        "Sensitive configuration"
    )

    response = conversation.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "no está configurado" in response.answer
    assert "Sensitive configuration" not in response.answer