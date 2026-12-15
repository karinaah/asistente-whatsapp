from unittest.mock import MagicMock

import pytest

from app.config.settings import settings
from app.exceptions.ai_exceptions import (
    LLMRateLimitError,
    LLMResponseError,
)
from app.models.assistant_chat import (
    AssistantChatRequest,
    AssistantChatResponse,
)
from app.models.semantic_intent import (
    SemanticIntent,
    SemanticIntentResult,
)
from app.services.assistant_chat_service import (
    AssistantChatService,
)


OPERATIONAL_INTENTS = [
    SemanticIntent.task_query,
    SemanticIntent.task_creation,
    SemanticIntent.planning,
    SemanticIntent.replanning,
    SemanticIntent.active_task_delay,
    SemanticIntent.remaining_minutes,
    SemanticIntent.recommendation,
    SemanticIntent.learning,
    SemanticIntent.explanation,
    SemanticIntent.follow_up,
]


@pytest.fixture
def assistant(monkeypatch):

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

    service = AssistantChatService()

    service.intent_detector = MagicMock()

    service.semantic_intent_service = MagicMock()

    service.llm_conversation_service = MagicMock()

    service.llm_conversation_service.chat.return_value = (
        AssistantChatResponse(
            answer="Entiendo, podemos conversar."
        )
    )

    service.conversation_memory_service = MagicMock()

    context = (
        service.conversation_memory_service
        .get_context.return_value
    )

    context.awaiting_remaining_minutes = False

    for handler in [
        "_handle_planning",
        "_handle_replanning",
        "_handle_active_task_delay",
        "_handle_remaining_minutes_follow_up",
        "_handle_recommendation",
        "_handle_learning",
        "_handle_explanation",
        "_handle_follow_up",
        "_handle_task_creation",
    ]:

        setattr(service, handler, MagicMock())

    return service


@pytest.fixture
def chat_request():

    return AssistantChatRequest(
        message="Necesito descansar",
        session_id="routing-test",
        user_id=1,
    )


def assert_no_business_operations(assistant):

    assistant._handle_planning.assert_not_called()
    assistant._handle_replanning.assert_not_called()
    assistant._handle_active_task_delay.assert_not_called()
    assistant._handle_remaining_minutes_follow_up.assert_not_called()
    assistant._handle_recommendation.assert_not_called()
    assistant._handle_learning.assert_not_called()
    assistant._handle_explanation.assert_not_called()
    assistant._handle_follow_up.assert_not_called()
    assistant._handle_task_creation.assert_not_called()

    assistant.intent_detector.detect.assert_not_called()

    assistant.conversation_memory_service.clear_awaiting_remaining_minutes.assert_not_called()


def test_semantic_conversation_bypasses_keyword_detector(
    assistant,
    chat_request,
):

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.conversation,
        )
    )

    db = MagicMock()

    response = assistant.chat(
        db=db,
        request=chat_request,
    )

    assert response.answer == (
        "Entiendo, podemos conversar."
    )

    assistant.llm_conversation_service.chat.assert_called_once_with(
        db=db,
        request=chat_request,
    )

    assert_no_business_operations(assistant)


@pytest.mark.parametrize(
    "intent",
    OPERATIONAL_INTENTS,
)
def test_operational_intents_are_not_executed_yet(
    assistant,
    chat_request,
    intent,
):

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(intent=intent)
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "no está habilitada" in response.answer

    assistant.llm_conversation_service.chat.assert_not_called()

    assert_no_business_operations(assistant)


def test_clarification_does_not_execute_operations(
    assistant,
    chat_request,
):

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.clarification,
        )
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "aclararme" in response.answer

    assert_no_business_operations(assistant)


def test_pending_state_does_not_intercept_conversation(
    assistant,
    chat_request,
):

    context = (
        assistant.conversation_memory_service
        .get_context.return_value
    )

    context.awaiting_remaining_minutes = True

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.conversation,
        )
    )

    db = MagicMock()

    assistant.chat(
        db=db,
        request=chat_request,
    )

    assistant.semantic_intent_service.classify.assert_called_once_with(
        db=db,
        request=chat_request,
        awaiting_remaining_minutes=True,
    )

    assistant.llm_conversation_service.chat.assert_called_once()

    assert_no_business_operations(assistant)


def test_cancellation_does_not_clear_pending_state(
    assistant,
    chat_request,
):

    context = (
        assistant.conversation_memory_service
        .get_context.return_value
    )

    context.awaiting_remaining_minutes = True

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.cancellation,
        )
    )

    db = MagicMock()

    response = assistant.chat(
        db=db,
        request=chat_request,
    )

    assert "no tengo habilitada" in response.answer
    assert "cancelé" not in response.answer

    assistant.conversation_memory_service.clear_awaiting_remaining_minutes.assert_not_called()

    assistant.llm_conversation_service.chat.assert_not_called()

    assert context.awaiting_remaining_minutes is True

    assert_no_business_operations(assistant)

def test_cancellation_without_pending_state(
    assistant,
    chat_request,
):

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.cancellation,
        )
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "ninguna" in response.answer

    assistant.conversation_memory_service.clear_awaiting_remaining_minutes.assert_not_called()

    assert_no_business_operations(assistant)


def test_unsupported_intent_does_not_execute(
    assistant,
    chat_request,
):

    assistant.semantic_intent_service.classify.return_value = (
        SemanticIntentResult(
            intent=SemanticIntent.unsupported,
        )
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "herramienta" in response.answer

    assert_no_business_operations(assistant)


@pytest.mark.parametrize(
    "error_class",
    [
        LLMResponseError,
        LLMRateLimitError,
    ],
)
def test_provider_failure_does_not_fallback_to_rules(
    assistant,
    chat_request,
    error_class,
):

    assistant.semantic_intent_service.classify.side_effect = (
        error_class("Sensitive internal error")
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "No pude interpretar" in response.answer
    assert "Sensitive internal error" not in response.answer

    assistant.llm_conversation_service.chat.assert_not_called()

    assert_no_business_operations(assistant)


def test_external_processing_disabled(
    assistant,
    chat_request,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "AURA_LLM_EXTERNAL_DATA_ENABLED",
        False,
    )

    response = assistant.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert "no está habilitado" in response.answer

    assistant.semantic_intent_service.classify.assert_not_called()

    assistant.llm_conversation_service.chat.assert_not_called()

    assistant.conversation_memory_service.get_context.assert_not_called()

    assert_no_business_operations(assistant)


def test_semantic_mode_requires_user(
    assistant,
    chat_request,
):

    request = chat_request.model_copy(
        update={"user_id": None}
    )

    response = assistant.chat(
        db=MagicMock(),
        request=request,
    )

    assert "usuario autenticado" in response.answer

    assistant.semantic_intent_service.classify.assert_not_called()

    assert_no_business_operations(assistant)