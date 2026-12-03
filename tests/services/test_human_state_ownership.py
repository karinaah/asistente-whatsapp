
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.registry import *
from app.models.user_db import UserDB
from app.models.human_state import HumanState
from app.models.human_state_db import HumanStateDB
from app.services.human_state_service import HumanStateService


@pytest.fixture
def ownership_db():

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(bind=engine)

    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")
        user_3 = UserDB(name="Usuario 3")

        db.add_all([user_1, user_2, user_3])
        db.commit()

        yield db, user_1.id, user_2.id, user_3.id

    finally:
        db.close()
        engine.dispose()


def test_human_state_save_persists_user_id(ownership_db):

    db, user_1, _, _ = ownership_db
    service = HumanStateService()

    saved = service.save(
        db=db,
        human_state=HumanState(available_minutes=60),
        user_id=user_1,
    )

    persisted = db.get(HumanStateDB, saved.id)

    assert persisted is not None
    assert persisted.user_id == user_1
    assert persisted.available_minutes == 60


def test_human_state_get_latest_for_user(ownership_db):

    db, user_1, _, _ = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=45),
        user_id=user_1,
    )

    state = service.get_latest(
        db=db,
        user_id=user_1,
    )

    assert state is not None
    assert state.available_minutes == 45


def test_human_state_isolation_between_users(ownership_db):

    db, user_1, user_2, _ = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=90),
        user_id=user_1,
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=30),
        user_id=user_2,
    )

    state_1 = service.get_latest(db=db, user_id=user_1)
    state_2 = service.get_latest(db=db, user_id=user_2)

    assert state_1 is not None
    assert state_2 is not None

    assert state_1.available_minutes == 90
    assert state_2.available_minutes == 30


def test_human_state_returns_latest_own_record(ownership_db):

    db, user_1, user_2, _ = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=60),
        user_id=user_1,
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=45),
        user_id=user_1,
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=15),
        user_id=user_2,
    )

    state = service.get_latest(db=db, user_id=user_1)

    assert state is not None
    assert state.available_minutes == 45


def test_human_state_user_without_records(ownership_db):

    db, user_1, user_2, user_3 = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=60),
        user_id=user_1,
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=30),
        user_id=user_2,
    )

    assert service.get_latest(
        db=db,
        user_id=user_3,
    ) is None


def test_human_state_user_cannot_access_legacy(ownership_db):

    db, user_1, _, _ = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=120),
    )

    assert service.get_latest(
        db=db,
        user_id=user_1,
    ) is None


def test_human_state_without_user_returns_only_legacy(
    ownership_db,
):

    db, user_1, user_2, _ = ownership_db
    service = HumanStateService()

    service.save(
        db=db,
        human_state=HumanState(available_minutes=120),
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=90),
        user_id=user_1,
    )

    service.save(
        db=db,
        human_state=HumanState(available_minutes=30),
        user_id=user_2,
    )

    state = service.get_latest(db=db)

    assert state is not None
    assert state.available_minutes == 120
