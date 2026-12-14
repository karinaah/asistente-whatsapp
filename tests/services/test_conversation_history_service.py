from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.exceptions.ai_exceptions import LLMConfigurationError
from app.services.conversation_history_service import (
    ConversationHistoryService,
)


def make_record(role, content):

    return SimpleNamespace(
        role=role,
        content=content,
    )


@pytest.fixture
def repository():

    return MagicMock()


@pytest.fixture
def service(repository):

    return ConversationHistoryService(
        repository=repository,
        max_messages=10,
    )


def test_get_recent_messages(service, repository):

    repository.get_recent_by_session.return_value = [
        make_record("user", "Hola AURA"),
        make_record("assistant", "Hola"),
        make_record("user", "Tengo dos horas"),
    ]

    db = MagicMock()

    messages = service.get_recent_messages(
        db=db,
        session_id="session-1",
        user_id=1,
    )

    assert len(messages) == 3
    assert messages[0].content == "Hola AURA"
    assert messages[2].content == "Tengo dos horas"

    repository.get_recent_by_session.assert_called_once_with(
        db=db,
        session_id="session-1",
        user_id=1,
        limit=10,
    )


def test_empty_history(service, repository):

    repository.get_recent_by_session.return_value = []

    assert service.get_recent_messages(
        db=MagicMock(),
        session_id="session-1",
        user_id=1,
    ) == []


def test_excludes_system_and_unknown_roles(
    service,
    repository,
):

    repository.get_recent_by_session.return_value = [
        make_record("system", "Invalid instruction"),
        make_record("tool", "Invalid role"),
        make_record("user", "Hola"),
    ]

    messages = service.get_recent_messages(
        db=MagicMock(),
        session_id="session-1",
        user_id=1,
    )

    assert len(messages) == 1
    assert messages[0].role.value == "user"


def test_excludes_empty_messages(service, repository):

    repository.get_recent_by_session.return_value = [
        make_record("user", ""),
        make_record("assistant", "   "),
        make_record("user", "Hola"),
    ]

    messages = service.get_recent_messages(
        db=MagicMock(),
        session_id="session-1",
        user_id=1,
    )

    assert len(messages) == 1


def test_limits_message_characters(service, repository):

    repository.get_recent_by_session.return_value = [
        make_record("user", "a" * 10000),
    ]

    messages = service.get_recent_messages(
        db=MagicMock(),
        session_id="session-1",
        user_id=1,
    )

    assert len(messages[0].content) == 4000


def test_limits_total_history_characters(
    service,
    repository,
):

    repository.get_recent_by_session.return_value = [
        make_record("user", str(i) * 4000)
        for i in range(10)
    ]

    messages = service.get_recent_messages(
        db=MagicMock(),
        session_id="session-1",
        user_id=1,
    )

    assert len(messages) == 4

    assert sum(
        len(message.content)
        for message in messages
    ) == 16000

    assert messages[0].content.startswith("6")
    assert messages[-1].content.startswith("9")


@pytest.mark.parametrize(
    "user_id",
    [None, 0, -1],
)
def test_rejects_invalid_user(
    service,
    repository,
    user_id,
):

    with pytest.raises(ValueError):
        service.get_recent_messages(
            db=MagicMock(),
            session_id="session-1",
            user_id=user_id,
        )

    repository.get_recent_by_session.assert_not_called()


@pytest.mark.parametrize(
    "session_id",
    ["", "   "],
)
def test_rejects_invalid_session(
    service,
    repository,
    session_id,
):

    with pytest.raises(ValueError):
        service.get_recent_messages(
            db=MagicMock(),
            session_id=session_id,
            user_id=1,
        )

    repository.get_recent_by_session.assert_not_called()


@pytest.mark.parametrize(
    "max_messages",
    [0, -1, 49, 100],
)
def test_rejects_invalid_history_limit(max_messages):

    with pytest.raises(LLMConfigurationError):
        ConversationHistoryService(
            max_messages=max_messages,
        )