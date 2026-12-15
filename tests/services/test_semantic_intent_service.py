from unittest.mock import MagicMock

import pytest

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMResponseError,
)
from app.models.assistant_chat import AssistantChatRequest
from app.models.llm import (
    LLMMessage,
    LLMResponse,
    LLMRole,
)
from app.models.semantic_intent import SemanticIntent
from app.services.semantic_intent_service import (
    SemanticIntentService,
)


@pytest.fixture
def llm():

    service = MagicMock()

    service.generate.return_value = LLMResponse(
        content='{"intent": "conversation"}',
        provider="mock",
        model="mock-llm",
        finish_reason="stop",
    )

    return service


@pytest.fixture
def history():

    service = MagicMock()
    service.get_recent_messages.return_value = []

    return service


@pytest.fixture
def classifier(llm, history):

    return SemanticIntentService(
        llm_service=llm,
        history_service=history,
    )


@pytest.fixture
def chat_request():

    return AssistantChatRequest(
        message="Hola AURA",
        session_id="semantic-test",
        user_id=1,
    )


@pytest.mark.parametrize(
    "intent",
    list(SemanticIntent),
)
def test_accepts_allowed_intents(
    classifier,
    llm,
    chat_request,
    intent,
):

    llm.generate.return_value.content = (
        f'{{"intent": "{intent.value}"}}'
    )

    result = classifier.classify(
        db=MagicMock(),
        request=chat_request,
        awaiting_remaining_minutes=True,
    )

    assert result.intent == intent


@pytest.mark.parametrize(
    "content",
    [
        "not JSON",
        "{}",
        "[]",
        '{"intent": "delete_database"}',
        '{"intent": "conversation", "user_id": 999}',
        '{"intent": null}',
        '{"intent": 123}',
        '```json\n{"intent": "conversation"}\n```',
        '{"intent": "conversation"} trailing text',
        "x" * 1001,
    ],
)
def test_rejects_invalid_responses(
    classifier,
    llm,
    chat_request,
    content,
):

    llm.generate.return_value.content = content

    with pytest.raises(LLMResponseError):

        classifier.classify(
            db=MagicMock(),
            request=chat_request,
        )


def test_rejects_incomplete_response(
    classifier,
    llm,
    chat_request,
):

    llm.generate.return_value.finish_reason = "length"

    with pytest.raises(LLMResponseError):

        classifier.classify(
            db=MagicMock(),
            request=chat_request,
        )


def test_includes_scoped_history(
    classifier,
    history,
    llm,
    chat_request,
):

    history.get_recent_messages.return_value = [
        LLMMessage(
            role=LLMRole.user,
            content="Tengo dos horas libres.",
        ),
        LLMMessage(
            role=LLMRole.assistant,
            content="Entendido.",
        ),
    ]

    db = MagicMock()

    classifier.classify(
        db=db,
        request=chat_request,
    )

    history.get_recent_messages.assert_called_once_with(
        db=db,
        session_id="semantic-test",
        user_id=1,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert len(request.messages) == 4

    assert [m.role for m in request.messages] == [
        LLMRole.system,
        LLMRole.user,
        LLMRole.assistant,
        LLMRole.user,
    ]

    assert request.messages[-1].content == "Hola AURA"


@pytest.mark.parametrize(
    "pending",
    [True, False],
)
def test_includes_pending_state(
    classifier,
    llm,
    chat_request,
    pending,
):

    classifier.classify(
        db=MagicMock(),
        request=chat_request,
        awaiting_remaining_minutes=pending,
    )

    request = llm.generate.call_args.kwargs["request"]

    expected = str(pending).lower()

    assert (
        f"awaiting_remaining_minutes: {expected}"
        in request.messages[0].content
    )


def test_remaining_minutes_requires_pending_state(
    classifier,
    llm,
    chat_request,
):

    llm.generate.return_value.content = (
        '{"intent": "remaining_minutes"}'
    )

    result = classifier.classify(
        db=MagicMock(),
        request=chat_request,
        awaiting_remaining_minutes=False,
    )

    assert result.intent == SemanticIntent.clarification


def test_blocks_external_processing(
    classifier,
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

    with pytest.raises(LLMConfigurationError):

        classifier.classify(
            db=MagicMock(),
            request=chat_request,
        )

    llm.generate.assert_not_called()
    history.get_recent_messages.assert_not_called()


def test_propagates_provider_error(
    classifier,
    llm,
    chat_request,
):

    llm.generate.side_effect = LLMRateLimitError(
        "Provider limit"
    )

    with pytest.raises(LLMRateLimitError):

        classifier.classify(
            db=MagicMock(),
            request=chat_request,
        )


def test_blank_message_does_not_call_llm(
    classifier,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"message": "   "}
    )

    result = classifier.classify(
        db=MagicMock(),
        request=request,
    )

    assert result.intent == SemanticIntent.clarification

    llm.generate.assert_not_called()


def test_rejects_long_message(
    classifier,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"message": "a" * 4001}
    )

    with pytest.raises(LLMResponseError):

        classifier.classify(
            db=MagicMock(),
            request=request,
        )

    llm.generate.assert_not_called()


@pytest.mark.parametrize(
    "user_id",
    [None, 0, -1],
)
def test_rejects_invalid_user(
    classifier,
    llm,
    chat_request,
    user_id,
):

    request = chat_request.model_copy(
        update={"user_id": user_id}
    )

    with pytest.raises(ValueError):

        classifier.classify(
            db=MagicMock(),
            request=request,
        )

    llm.generate.assert_not_called()


def test_rejects_blank_session(
    classifier,
    llm,
    chat_request,
):

    request = chat_request.model_copy(
        update={"session_id": "   "}
    )

    with pytest.raises(ValueError):

        classifier.classify(
            db=MagicMock(),
            request=request,
        )

    llm.generate.assert_not_called()


def test_uses_bounded_output_tokens(
    classifier,
    llm,
    chat_request,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_MAX_OUTPUT_TOKENS",
        1024,
    )

    classifier.classify(
        db=MagicMock(),
        request=chat_request,
    )

    request = llm.generate.call_args.kwargs["request"]

    assert request.max_output_tokens == 512