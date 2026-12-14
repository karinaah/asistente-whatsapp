from unittest.mock import MagicMock

import pytest

from app.models.assistant_chat import (
    AssistantChatRequest,
    AssistantChatResponse,
)
from app.services.conversation_workflow_service import (
    ConversationWorkflowService,
)


@pytest.fixture
def assistant():

    service = MagicMock()

    service.chat.return_value = AssistantChatResponse(
        answer="Hola, soy AURA."
    )

    return service


@pytest.fixture
def repository():

    return MagicMock()


@pytest.fixture
def workflow(assistant, repository):

    return ConversationWorkflowService(
        assistant_chat_service=assistant,
        message_repository=repository,
    )


@pytest.fixture
def chat_request():

    return AssistantChatRequest(
        message="Hola",
        session_id="session-1",
        user_id=1,
    )


def test_returns_assistant_response(
    workflow,
    chat_request,
):

    response = workflow.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert response.answer == "Hola, soy AURA."


def test_delegates_to_assistant(
    workflow,
    assistant,
    chat_request,
):

    db = MagicMock()

    workflow.chat(
        db=db,
        request=chat_request,
    )

    assistant.chat.assert_called_once_with(
        db=db,
        request=chat_request,
    )


def test_persists_both_messages(
    workflow,
    repository,
    chat_request,
):

    db = MagicMock()

    workflow.chat(
        db=db,
        request=chat_request,
    )

    repository.add_exchange.assert_called_once_with(
        db=db,
        session_id="session-1",
        user_id=1,
        user_content="Hola",
        assistant_content="Hola, soy AURA.",
    )

    repository.add.assert_not_called()


def test_generates_response_before_persistence(
    workflow,
    assistant,
    repository,
    chat_request,
):

    def generate_response(**kwargs):

        repository.add_exchange.assert_not_called()

        return AssistantChatResponse(
            answer="Respuesta de prueba"
        )

    assistant.chat.side_effect = generate_response

    workflow.chat(
        db=MagicMock(),
        request=chat_request,
    )

    assert repository.add_exchange.call_count == 1


def test_does_not_persist_when_assistant_fails(
    workflow,
    assistant,
    repository,
    chat_request,
):

    assistant.chat.side_effect = RuntimeError(
        "Simulated failure"
    )

    with pytest.raises(RuntimeError):
        workflow.chat(
            db=MagicMock(),
            request=chat_request,
        )

    repository.add_exchange.assert_not_called()


@pytest.mark.parametrize(
    "user_id",
    [None, 0, -1],
)
def test_rejects_invalid_user(
    workflow,
    assistant,
    repository,
    chat_request,
    user_id,
):

    invalid_request = chat_request.model_copy(
        update={"user_id": user_id}
    )

    with pytest.raises(ValueError):
        workflow.chat(
            db=MagicMock(),
            request=invalid_request,
        )

    assistant.chat.assert_not_called()
    repository.add_exchange.assert_not_called()


def test_rejects_blank_session(
    workflow,
    assistant,
    repository,
    chat_request,
):

    invalid_request = chat_request.model_copy(
        update={"session_id": "   "}
    )

    with pytest.raises(ValueError):
        workflow.chat(
            db=MagicMock(),
            request=invalid_request,
        )

    assistant.chat.assert_not_called()
    repository.add_exchange.assert_not_called()