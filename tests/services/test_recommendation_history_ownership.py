
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.registry import *
from app.models.user_db import UserDB
from app.models.task import Task
from app.models.recommendation import Recommendation
from app.models.recommendation_history_db import (
    RecommendationHistoryDB,
)
from app.services.recommendation_history_service import (
    RecommendationHistoryService,
)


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


def build_recommendation(title: str) -> Recommendation:

    return Recommendation(
        task=Task(
            title=title,
            estimated_minutes=30,
        ),
        score=0.85,
        summary=f"Recomendacion: {title}",
        reasons=[],
    )


def test_recommendation_history_persists_user_id(
    ownership_db,
):

    db, user_1, _, _ = ownership_db
    service = RecommendationHistoryService()

    saved = service.save(
        db=db,
        recommendation=build_recommendation(
            "Tarea privada"
        ),
        human_state=None,
        user_id=user_1,
    )

    persisted = db.get(
        RecommendationHistoryDB,
        saved.id,
    )

    assert persisted is not None
    assert persisted.user_id == user_1
    assert persisted.task_title == "Tarea privada"


def test_recommendation_history_get_all_isolated(
    ownership_db,
):

    db, user_1, user_2, _ = ownership_db
    service = RecommendationHistoryService()

    service.save(
        db=db,
        recommendation=build_recommendation("Usuario 1"),
        human_state=None,
        user_id=user_1,
    )

    service.save(
        db=db,
        recommendation=build_recommendation("Usuario 2"),
        human_state=None,
        user_id=user_2,
    )

    history_1 = service.get_all(db=db, user_id=user_1)
    history_2 = service.get_all(db=db, user_id=user_2)

    assert len(history_1) == 1
    assert len(history_2) == 1

    assert history_1[0].task_title == "Usuario 1"
    assert history_2[0].task_title == "Usuario 2"


def test_recommendation_history_latest_own_record(
    ownership_db,
):

    db, user_1, user_2, _ = ownership_db
    service = RecommendationHistoryService()

    for title, owner in [
        ("Primera recomendacion", user_1),
        ("Ultima recomendacion propia", user_1),
        ("Recomendacion otro usuario", user_2),
    ]:

        service.save(
            db=db,
            recommendation=build_recommendation(title),
            human_state=None,
            user_id=owner,
        )

    latest = service.get_latest(
        db=db,
        user_id=user_1,
    )

    assert latest is not None
    assert latest.task_title == (
        "Ultima recomendacion propia"
    )


def test_recommendation_history_user_without_records(
    ownership_db,
):

    db, user_1, _, user_3 = ownership_db
    service = RecommendationHistoryService()

    service.save(
        db=db,
        recommendation=build_recommendation("Usuario 1"),
        human_state=None,
        user_id=user_1,
    )

    assert service.get_all(
        db=db,
        user_id=user_3,
    ) == []

    assert service.get_latest(
        db=db,
        user_id=user_3,
    ) is None


def test_recommendation_history_excludes_legacy(
    ownership_db,
):

    db, user_1, _, _ = ownership_db
    service = RecommendationHistoryService()

    service.save(
        db=db,
        recommendation=build_recommendation(
            "Recomendacion historica"
        ),
        human_state=None,
    )

    assert service.get_all(
        db=db,
        user_id=user_1,
    ) == []

    assert service.get_latest(
        db=db,
        user_id=user_1,
    ) is None


def test_recommendation_history_without_user_only_legacy(
    ownership_db,
):

    db, user_1, user_2, _ = ownership_db
    service = RecommendationHistoryService()

    for title, owner in [
        ("Recomendacion historica", None),
        ("Recomendacion usuario 1", user_1),
        ("Recomendacion usuario 2", user_2),
    ]:

        service.save(
            db=db,
            recommendation=build_recommendation(title),
            human_state=None,
            user_id=owner,
        )

    history = service.get_all(db=db)
    latest = service.get_latest(db=db)

    assert len(history) == 1
    assert history[0].task_title == (
        "Recomendacion historica"
    )

    assert latest is not None
    assert latest.task_title == (
        "Recomendacion historica"
    )
