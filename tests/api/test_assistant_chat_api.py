from uuid import uuid4

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.models.user_db import UserDB
from app.config.auth_dependencies import get_current_user
from app.config.database import SessionLocal

client = TestClient(app)
@pytest.fixture
def authenticated_user():
    db = SessionLocal()

    try:
        user = UserDB(
            name=f"Usuario test {uuid4().hex}",
        )

        db.add(user)
        db.commit()
        db.refresh(user)

        user_id = user.id

        app.dependency_overrides[get_current_user] = (
            lambda: user
        )

        yield user_id

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        db.close()

def test_assistant_chat_accepts_session_id(
    authenticated_user,
):
    response = client.post(
        "/assistant/chat",
        json={
            "message": "Hola",
            "session_id": "work",
        },
    )

    assert response.status_code == 200


def test_assistant_chat_sessions_are_isolated(
    authenticated_user,
):
    work_response = client.post(
        "/assistant/chat",
        json={
            "message": "Planifica mi día",
            "session_id": "work",
        },
    )

    personal_response = client.post(
        "/assistant/chat",
        json={
            "message": "¿Qué hago ahora?",
            "session_id": "personal",
        },
    )

    assert work_response.status_code == 200
    assert personal_response.status_code == 200

    from app.repositories.conversation_memory_repository import (
        ConversationMemoryRepository,
    )
    from app.models.assistant_intent import AssistantIntent

    db = SessionLocal()

    try:
        repository = ConversationMemoryRepository()

        work_context = repository.get(
            db,
            session_id="work",
            user_id=authenticated_user,
        )

        personal_context = repository.get(
            db,
            session_id="personal",
            user_id=authenticated_user,
        )

        assert work_context is not None
        assert personal_context is not None

        assert (
            work_context.last_intent
            == AssistantIntent.planning
        )

        assert (
            personal_context.last_intent
            == AssistantIntent.recommendation
        )

    finally:
        db.close()

def test_assistant_chat_persists_user_id(
    authenticated_user,
):
    from app.models.conversation_context_db import (
        ConversationContextDB,
    )

    db = SessionLocal()

    session_id = f"user-api-session-{uuid4().hex}"

    try:
        response = client.post(
            "/assistant/chat",
            json={
                "message": "Hola",
                "session_id": session_id,
            },
        )

        assert response.status_code == 200

        context_db = (
            db.query(ConversationContextDB)
            .filter(
                ConversationContextDB.session_id
                == session_id
            )
            .first()
        )

        assert context_db is not None
        assert context_db.user_id == authenticated_user

    finally:
        db.close()

def test_assistant_chat_requires_authentication():
    response = client.post(
        "/assistant/chat",
        json={
            "message": "Hola",
            "session_id": uuid4().hex,
        },
    )

    assert response.status_code == 401

def test_assistant_chat_ignores_spoofed_user_id(
    authenticated_user,
):
    from app.models.conversation_context_db import (
        ConversationContextDB,
    )

    db = SessionLocal()
    session_id = f"spoof-test-{uuid4().hex}"

    try:
        other_user = UserDB(
            name=f"Otro usuario {uuid4().hex}",
        )

        db.add(other_user)
        db.commit()
        db.refresh(other_user)

        response = client.post(
            "/assistant/chat",
            json={
                "message": "Hola",
                "session_id": session_id,
                "user_id": other_user.id,
            },
        )

        assert response.status_code == 200

        contexts = (
            db.query(ConversationContextDB)
            .filter(
                ConversationContextDB.session_id
                == session_id
            )
            .all()
        )

        assert len(contexts) == 1
        assert contexts[0].user_id == authenticated_user
        assert contexts[0].user_id != other_user.id

    finally:
        db.close()

def test_assistant_chat_isolates_users_with_same_session_id(
    authenticated_user,
):
    from app.repositories.conversation_memory_repository import (
        ConversationMemoryRepository,
    )
    from app.models.assistant_intent import AssistantIntent

    db = SessionLocal()
    session_id = f"shared-session-{uuid4().hex}"

    try:
        other_user = UserDB(
            name=f"Otro usuario {uuid4().hex}",
        )

        db.add(other_user)
        db.commit()
        db.refresh(other_user)

        first_response = client.post(
            "/assistant/chat",
            json={
                "message": "Planifica mi día",
                "session_id": session_id,
            },
        )

        assert first_response.status_code == 200

        app.dependency_overrides[get_current_user] = (
            lambda: other_user
        )

        second_response = client.post(
            "/assistant/chat",
            json={
                "message": "¿Qué hago ahora?",
                "session_id": session_id,
            },
        )

        assert second_response.status_code == 200

        repository = ConversationMemoryRepository()

        first_context = repository.get(
            db,
            session_id=session_id,
            user_id=authenticated_user,
        )

        second_context = repository.get(
            db,
            session_id=session_id,
            user_id=other_user.id,
        )

        assert first_context is not None
        assert second_context is not None

        assert first_context.last_intent == (
            AssistantIntent.planning
        )

        assert second_context.last_intent == (
            AssistantIntent.recommendation
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        db.close()