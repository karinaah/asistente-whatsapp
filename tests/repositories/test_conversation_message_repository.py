from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.conversation_message_db import ConversationMessageDB
from app.models.user_db import UserDB
from app.repositories.conversation_message_repository import (
    ConversationMessageRepository,
)
from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

def create_test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    Base.metadata.create_all(engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    return TestingSessionLocal()


def test_get_by_session_isolates_conversation_messages():
    db = create_test_db()

    try:
        user = UserDB(name="Test User")
        db.add(user)
        db.commit()
        db.refresh(user)

        repository = ConversationMessageRepository()

        repository.add(
            db=db,
            session_id="session-one",
            user_id=user.id,
            role="user",
            content="Mensaje de sesión uno",
        )

        repository.add(
            db=db,
            session_id="session-one",
            user_id=user.id,
            role="assistant",
            content="Respuesta de sesión uno",
        )

        repository.add(
            db=db,
            session_id="session-two",
            user_id=user.id,
            role="user",
            content="Mensaje de sesión dos",
        )

        messages = repository.get_by_session(
            db=db,
            session_id="session-one",
            user_id=user.id,
        )

        assert len(messages) == 2

        assert messages[0].role == "user"
        assert messages[0].content == "Mensaje de sesión uno"

        assert messages[1].role == "assistant"
        assert messages[1].content == "Respuesta de sesión uno"

    finally:
        db.close()

def test_get_by_session_without_user_does_not_expose_private_messages():
    db = create_test_db()

    try:
        user = UserDB(name="Usuario privado")
        db.add(user)
        db.commit()
        db.refresh(user)

        repository = ConversationMessageRepository()

        repository.add(
            db=db,
            session_id="private-session",
            user_id=user.id,
            role="user",
            content="Mensaje privado",
        )

        messages = repository.get_by_session(
            db=db,
            session_id="private-session",
        )

        assert messages == []

    finally:
        db.close()

def test_get_by_session_isolates_messages_between_users():
    db = create_test_db()

    try:
        user_one = UserDB(name="Usuario uno")
        user_two = UserDB(name="Usuario dos")

        db.add_all([user_one, user_two])
        db.commit()
        db.refresh(user_one)
        db.refresh(user_two)

        repository = ConversationMessageRepository()

        repository.add(
            db=db,
            session_id="shared-session",
            user_id=user_one.id,
            role="user",
            content="Mensaje privado usuario uno",
        )

        repository.add(
            db=db,
            session_id="shared-session",
            user_id=user_two.id,
            role="user",
            content="Mensaje privado usuario dos",
        )

        messages_one = repository.get_by_session(
            db=db,
            session_id="shared-session",
            user_id=user_one.id,
        )

        messages_two = repository.get_by_session(
            db=db,
            session_id="shared-session",
            user_id=user_two.id,
        )

        assert len(messages_one) == 1
        assert messages_one[0].content == "Mensaje privado usuario uno"

        assert len(messages_two) == 1
        assert messages_two[0].content == "Mensaje privado usuario dos"

    finally:
        db.close()

def test_get_recent_by_session_returns_latest_messages_in_order():
    db = create_test_db()

    try:
        user = UserDB(name="Usuario historial")
        db.add(user)
        db.commit()

        repository = ConversationMessageRepository()

        for index in range(15):
            repository.add(
                db=db,
                session_id="history-session",
                user_id=user.id,
                role="user",
                content=f"Mensaje {index}",
            )

        messages = repository.get_recent_by_session(
            db=db,
            session_id="history-session",
            user_id=user.id,
            limit=5,
        )

        assert len(messages) == 5

        assert [message.content for message in messages] == [
            "Mensaje 10",
            "Mensaje 11",
            "Mensaje 12",
            "Mensaje 13",
            "Mensaje 14",
        ]

    finally:
        db.close()


def test_get_recent_by_session_orders_equal_timestamps():
    db = create_test_db()

    try:
        user = UserDB(name="Usuario timestamps")
        db.add(user)
        db.commit()

        timestamp = datetime(2026, 1, 1, 10, 0)

        for index in range(5):
            db.add(
                ConversationMessageDB(
                    session_id="timestamp-session",
                    user_id=user.id,
                    role="user",
                    content=f"Mensaje {index}",
                    created_at=timestamp,
                )
            )

        db.commit()

        repository = ConversationMessageRepository()

        messages = repository.get_recent_by_session(
            db=db,
            session_id="timestamp-session",
            user_id=user.id,
            limit=3,
        )

        assert [message.content for message in messages] == [
            "Mensaje 2",
            "Mensaje 3",
            "Mensaje 4",
        ]

    finally:
        db.close()

def test_recent_history_isolates_users_and_sessions():
    db = create_test_db()

    try:
        user_one = UserDB(name="Usuario uno")
        user_two = UserDB(name="Usuario dos")

        db.add_all([user_one, user_two])
        db.commit()

        repository = ConversationMessageRepository()

        repository.add_exchange(
            db=db,
            session_id="shared-session",
            user_id=user_one.id,
            user_content="Mensaje usuario uno",
            assistant_content="Respuesta usuario uno",
        )

        repository.add_exchange(
            db=db,
            session_id="shared-session",
            user_id=user_two.id,
            user_content="Mensaje usuario dos",
            assistant_content="Respuesta usuario dos",
        )

        repository.add_exchange(
            db=db,
            session_id="other-session",
            user_id=user_one.id,
            user_content="Mensaje otra sesión",
            assistant_content="Respuesta otra sesión",
        )

        messages = repository.get_recent_by_session(
            db=db,
            session_id="shared-session",
            user_id=user_one.id,
            limit=10,
        )

        assert len(messages) == 2

        assert [message.content for message in messages] == [
            "Mensaje usuario uno",
            "Respuesta usuario uno",
        ]

        assert all(
            message.user_id == user_one.id
            for message in messages
        )

        anonymous_messages = repository.get_recent_by_session(
            db=db,
            session_id="shared-session",
            limit=10,
        )

        assert anonymous_messages == []

    finally:
        db.close()


@pytest.mark.parametrize("limit", [0, -1, 51])
def test_recent_history_rejects_invalid_limit(limit):
    db = create_test_db()

    try:
        repository = ConversationMessageRepository()

        with pytest.raises(ValueError):
            repository.get_recent_by_session(
                db=db,
                session_id="test-session",
                user_id=1,
                limit=limit,
            )

    finally:
        db.close()

def test_add_exchange_persists_both_messages():
    db = create_test_db()

    try:
        user = UserDB(name="Usuario exchange")
        db.add(user)
        db.commit()

        repository = ConversationMessageRepository()

        repository.add_exchange(
            db=db,
            session_id="exchange-session",
            user_id=user.id,
            user_content="Hola AURA",
            assistant_content="Hola, ¿cómo estás?",
        )

        messages = repository.get_by_session(
            db=db,
            session_id="exchange-session",
            user_id=user.id,
        )

        assert len(messages) == 2

        assert [message.role for message in messages] == [
            "user",
            "assistant",
        ]

        assert messages[0].content == "Hola AURA"
        assert messages[1].content == "Hola, ¿cómo estás?"

    finally:
        db.close()


def test_add_exchange_rolls_back_both_messages_on_failure():
    db = create_test_db()

    try:
        user = UserDB(name="Usuario rollback")
        db.add(user)
        db.commit()

        user_id = user.id

        repository = ConversationMessageRepository()

        repository.add_exchange(
            db=db,
            session_id="rollback-session",
            user_id=user_id,
            user_content="Mensaje anterior",
            assistant_content="Respuesta anterior",
        )

        with pytest.raises(IntegrityError):
            repository.add_exchange(
                db=db,
                session_id="rollback-session",
                user_id=user_id,
                user_content="Mensaje que no debe persistir",
                assistant_content=None,
            )

        messages = repository.get_by_session(
            db=db,
            session_id="rollback-session",
            user_id=user_id,
        )

        assert len(messages) == 2

        assert [message.content for message in messages] == [
            "Mensaje anterior",
            "Respuesta anterior",
        ]

        repository.add_exchange(
            db=db,
            session_id="rollback-session",
            user_id=user_id,
            user_content="Nuevo mensaje válido",
            assistant_content="Nueva respuesta válida",
        )

        messages = repository.get_by_session(
            db=db,
            session_id="rollback-session",
            user_id=user_id,
        )

        assert len(messages) == 4

    finally:
        db.close()
