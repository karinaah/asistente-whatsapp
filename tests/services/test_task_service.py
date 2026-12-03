from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.routine_db import RoutineDB
from app.models.task import Task
from app.models.task_db import TaskDB
from app.models.user_db import UserDB
from app.services.task_service import TaskService


def create_test_db():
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

    return TestingSessionLocal()


def test_get_plannable_filters_tasks_by_user():
    db = create_test_db()

    try:
        user_1 = UserDB(name="User 1")
        user_2 = UserDB(name="User 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        service.create(
            db,
            Task(
                user_id=user_1.id,
                title="Tarea usuario 1",
                estimated_minutes=30,
            ),
        )

        service.create(
            db,
            Task(
                user_id=user_2.id,
                title="Tarea usuario 2",
                estimated_minutes=30,
            ),
        )

        service.create(
            db,
            Task(
                title="Tarea legacy",
                estimated_minutes=30,
            ),
        )

        tasks = service.get_plannable(
            db,
            user_id=user_1.id,
        )

        titles = {
            task.title
            for task in tasks
        }

        assert "Tarea usuario 1" in titles
        assert "Tarea legacy" not in titles
        assert "Tarea usuario 2" not in titles

        assert len(tasks) == 1
        assert all(task.user_id == user_1.id for task in tasks)
    finally:
        db.close()

def test_mark_completed_does_not_modify_other_user_task():
    db = create_test_db()

    try:
        user_1 = UserDB(name="User 1")
        user_2 = UserDB(name="User 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        other_task = service.create(
            db,
            Task(
                user_id=user_2.id,
                title="Tarea de otro usuario",
                estimated_minutes=30,
            ),
        )

        result = service.mark_completed(
            db,
            task_id=other_task.id,
            user_id=user_1.id,
        )

        db.refresh(other_task)

        assert result is None
        assert other_task.status == "pendiente"

    finally:
        db.close()


def test_get_for_user_excludes_other_users_and_legacy_tasks():
    db = create_test_db()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        service.create(
            db,
            Task(
                user_id=user_1.id,
                title="Tarea privada usuario 1",
                estimated_minutes=30,
            ),
        )

        service.create(
            db,
            Task(
                user_id=user_2.id,
                title="Tarea privada usuario 2",
                estimated_minutes=30,
            ),
        )

        service.create(
            db,
            Task(
                title="Tarea sin propietario",
                estimated_minutes=30,
            ),
        )

        tasks = service.get_for_user(
            db=db,
            user_id=user_1.id,
        )

        assert len(tasks) == 1
        assert tasks[0].title == "Tarea privada usuario 1"
        assert tasks[0].user_id == user_1.id

    finally:
        db.close()
