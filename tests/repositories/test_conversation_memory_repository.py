import pytest

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.assistant_intent import AssistantIntent
from app.models.conversation_context import ConversationContext
from app.models.conversation_context_db import ConversationContextDB
from app.models.user_db import UserDB
from app.repositories.conversation_memory_repository import (
    ConversationMemoryRepository,
)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def repository():
    return ConversationMemoryRepository()


@pytest.fixture
def users(db):
    user_one = UserDB(name="Usuario uno")
    user_two = UserDB(name="Usuario dos")

    db.add_all([user_one, user_two])
    db.commit()

    db.refresh(user_one)
    db.refresh(user_two)

    return user_one, user_two


def test_get_returns_empty_context_when_none_exists(
    db, repository
):
    assert repository.get(db) == ConversationContext()


def test_save_persists_pending_followup_state(
    db, repository
):
    context = ConversationContext(
        awaiting_remaining_minutes=True,
        pending_active_task_id=42,
    )

    repository.save(db, context)

    stored_context = repository.get(db)

    assert stored_context.awaiting_remaining_minutes is True
    assert stored_context.pending_active_task_id == 42


def test_clear_removes_persisted_context(
    db, repository
):
    context = ConversationContext(
        awaiting_remaining_minutes=True,
        pending_active_task_id=42,
    )

    repository.save(db, context)
    repository.clear(db)

    assert repository.get(db) == ConversationContext()

    assert db.query(ConversationContextDB).count() == 0


def test_sessions_keep_independent_contexts(
    db, repository
):
    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="work",
    )

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.recommendation,
        ),
        session_id="personal",
    )

    assert (
        repository.get(db, session_id="work").last_intent
        == AssistantIntent.planning
    )

    assert (
        repository.get(db, session_id="personal").last_intent
        == AssistantIntent.recommendation
    )


def test_conversation_context_can_be_associated_with_user(
    db, users
):
    user_one, _ = users

    context_db = ConversationContextDB(
        session_id="user-session",
        user_id=user_one.id,
    )

    db.add(context_db)
    db.commit()
    db.refresh(context_db)

    assert context_db.user_id == user_one.id


def test_save_associates_context_with_user(
    db, repository, users
):
    user_one, _ = users

    stored_context = repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="work",
        user_id=user_one.id,
    )

    assert stored_context.user_id == user_one.id
    assert stored_context.session_id == "work"


def test_save_updates_existing_context_for_same_user(
    db, repository, users
):
    user_one, _ = users

    original = repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="work",
        user_id=user_one.id,
    )

    original_id = original.id

    updated = repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.recommendation,
        ),
        session_id="work",
        user_id=user_one.id,
    )

    assert updated.id == original_id
    assert updated.user_id == user_one.id
    assert updated.last_intent == (
        AssistantIntent.recommendation.value
    )

    assert db.query(ConversationContextDB).count() == 1


def test_same_session_id_isolated_between_users(
    db, repository, users
):
    user_one, user_two = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="shared",
        user_id=user_one.id,
    )

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.recommendation,
        ),
        session_id="shared",
        user_id=user_two.id,
    )

    context_one = repository.get(
        db,
        session_id="shared",
        user_id=user_one.id,
    )

    context_two = repository.get(
        db,
        session_id="shared",
        user_id=user_two.id,
    )

    assert context_one.last_intent == AssistantIntent.planning
    assert context_two.last_intent == AssistantIntent.recommendation

    assert db.query(ConversationContextDB).count() == 2


def test_get_cannot_read_another_users_context(
    db, repository, users
):
    user_one, user_two = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="private",
        user_id=user_one.id,
    )

    context = repository.get(
        db,
        session_id="private",
        user_id=user_two.id,
    )

    assert context == ConversationContext()


def test_get_without_user_cannot_read_private_context(
    db, repository, users
):
    user_one, _ = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="private",
        user_id=user_one.id,
    )

    assert (
        repository.get(db, session_id="private")
        == ConversationContext()
    )


def test_authenticated_user_cannot_read_legacy_context(
    db, repository, users
):
    user_one, _ = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="legacy",
    )

    assert repository.get(
        db,
        session_id="legacy",
        user_id=user_one.id,
    ) == ConversationContext()


def test_save_without_user_preserves_private_context(
    db, repository, users
):
    user_one, _ = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="shared",
        user_id=user_one.id,
    )

    legacy = repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.recommendation,
        ),
        session_id="shared",
    )

    private_context = repository.get(
        db,
        session_id="shared",
        user_id=user_one.id,
    )

    legacy_context = repository.get(
        db,
        session_id="shared",
    )

    assert legacy.user_id is None

    assert (
        private_context.last_intent
        == AssistantIntent.planning
    )

    assert (
        legacy_context.last_intent
        == AssistantIntent.recommendation
    )

    assert db.query(ConversationContextDB).count() == 2


def test_authenticated_save_preserves_legacy_context(
    db, repository, users
):
    user_one, _ = users

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.planning,
        ),
        session_id="shared",
    )

    repository.save(
        db,
        ConversationContext(
            last_intent=AssistantIntent.recommendation,
        ),
        session_id="shared",
        user_id=user_one.id,
    )

    assert (
        repository.get(
            db,
            session_id="shared",
        ).last_intent
        == AssistantIntent.planning
    )

    assert (
        repository.get(
            db,
            session_id="shared",
            user_id=user_one.id,
        ).last_intent
        == AssistantIntent.recommendation
    )

    assert db.query(ConversationContextDB).count() == 2


def test_clear_without_user_cannot_delete_private_context(
    db, repository, users
):
    user_one, _ = users

    context = ConversationContext(
        awaiting_remaining_minutes=True,
        pending_active_task_id=10,
    )

    repository.save(
        db,
        context,
        session_id="private",
        user_id=user_one.id,
    )

    repository.clear(
        db,
        session_id="private",
    )

    assert repository.get(
        db,
        session_id="private",
        user_id=user_one.id,
    ) == context


def test_clear_cannot_delete_another_users_context(
    db, repository, users
):
    user_one, user_two = users

    context = ConversationContext(
        awaiting_remaining_minutes=True,
        pending_active_task_id=10,
    )

    repository.save(
        db,
        context,
        session_id="private",
        user_id=user_one.id,
    )

    repository.clear(
        db,
        session_id="private",
        user_id=user_two.id,
    )

    assert repository.get(
        db,
        session_id="private",
        user_id=user_one.id,
    ) == context


def test_clear_allows_session_owner_to_delete_context(
    db, repository, users
):
    user_one, _ = users

    repository.save(
        db,
        ConversationContext(
            awaiting_remaining_minutes=True,
            pending_active_task_id=10,
        ),
        session_id="private",
        user_id=user_one.id,
    )

    repository.clear(
        db,
        session_id="private",
        user_id=user_one.id,
    )

    assert repository.get(
        db,
        session_id="private",
        user_id=user_one.id,
    ) == ConversationContext()

    assert db.query(ConversationContextDB).count() == 0


def test_clear_only_removes_selected_owner_context(
    db, repository, users
):
    user_one, user_two = users

    context_one = ConversationContext(
        last_intent=AssistantIntent.planning,
    )

    context_two = ConversationContext(
        last_intent=AssistantIntent.recommendation,
    )

    legacy_context = ConversationContext(
        awaiting_remaining_minutes=True,
        pending_active_task_id=42,
    )

    repository.save(
        db,
        context_one,
        session_id="shared",
        user_id=user_one.id,
    )

    repository.save(
        db,
        context_two,
        session_id="shared",
        user_id=user_two.id,
    )

    repository.save(
        db,
        legacy_context,
        session_id="shared",
    )

    repository.clear(
        db,
        session_id="shared",
        user_id=user_one.id,
    )

    assert repository.get(
        db,
        session_id="shared",
        user_id=user_one.id,
    ) == ConversationContext()

    assert repository.get(
        db,
        session_id="shared",
        user_id=user_two.id,
    ) == context_two

    assert repository.get(
        db,
        session_id="shared",
    ) == legacy_context

    assert db.query(ConversationContextDB).count() == 2


def test_clear_legacy_preserves_authenticated_contexts(
    db, repository, users
):
    user_one, user_two = users

    context = ConversationContext(
        last_intent=AssistantIntent.planning,
    )

    for user_id in [user_one.id, user_two.id, None]:
        repository.save(
            db,
            context,
            session_id="shared",
            user_id=user_id,
        )

    repository.clear(
        db,
        session_id="shared",
    )

    assert repository.get(
        db,
        session_id="shared",
    ) == ConversationContext()

    for user_id in [user_one.id, user_two.id]:
        assert repository.get(
            db,
            session_id="shared",
            user_id=user_id,
        ) == context

    assert db.query(ConversationContextDB).count() == 2


def test_duplicate_session_for_same_user_is_rejected(
    db, users
):
    user_one, _ = users

    db.add(
        ConversationContextDB(
            session_id="duplicate",
            user_id=user_one.id,
        )
    )

    db.commit()

    db.add(
        ConversationContextDB(
            session_id="duplicate",
            user_id=user_one.id,
        )
    )

    with pytest.raises(IntegrityError):
        db.commit()

    db.rollback()

    assert db.query(ConversationContextDB).count() == 1


def test_duplicate_legacy_session_is_rejected(db):
    db.add(
        ConversationContextDB(
            session_id="duplicate",
            user_id=None,
        )
    )

    db.commit()

    db.add(
        ConversationContextDB(
            session_id="duplicate",
            user_id=None,
        )
    )

    with pytest.raises(IntegrityError):
        db.commit()

    db.rollback()

    assert db.query(ConversationContextDB).count() == 1