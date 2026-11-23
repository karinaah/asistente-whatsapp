
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.config.database import Base
from app.config.dependencies import get_db
from app.config.auth_dependencies import get_current_user
from app.models.task import Task
from app.models.user_db import UserDB
from app.services.task_service import TaskService


def test_get_tasks_isolated_between_users():
    """La API solo devuelve tareas del usuario autenticado."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()

        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        service.create(
            db=db,
            task=Task(
                user_id=user_1.id,
                title="Tarea usuario 1",
                estimated_minutes=30,
            ),
        )

        service.create(
            db=db,
            task=Task(
                user_id=user_2.id,
                title="Tarea usuario 2",
                estimated_minutes=45,
            ),
        )

        service.create(
            db=db,
            task=Task(
                title="Tarea sin propietario",
                estimated_minutes=20,
            ),
        )

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user_1
        )

        client = TestClient(app)

        response = client.get("/tasks/")

        assert response.status_code == 200

        tasks = response.json()

        assert len(tasks) == 1
        assert tasks[0]["title"] == "Tarea usuario 1"
        assert tasks[0]["user_id"] == user_1.id

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_get_task_by_id_isolated_between_users():
    """Un usuario no puede consultar tareas ajenas."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        other_task = service.create(
            db=db,
            task=Task(
                user_id=user_2.id,
                title="Tarea privada usuario 2",
                estimated_minutes=30,
            ),
        )

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user_1
        )

        client = TestClient(app)

        response = client.get(
            f"/tasks/{other_task.id}"
        )

        assert response.status_code == 404

        # Comprobamos que la tarea sigue existiendo.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=other_task.id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user_2.id
        assert saved_task.title == "Tarea privada usuario 2"

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_complete_task_does_not_modify_other_user_data():
    """No permite completar tareas ajenas en SQLite."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        other_task = service.create(
            db=db,
            task=Task(
                user_id=user_2.id,
                title="Tarea pendiente usuario 2",
                estimated_minutes=30,
            ),
        )

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user_1
        )

        client = TestClient(app)

        response = client.patch(
            f"/tasks/{other_task.id}/complete"
        )

        assert response.status_code == 404

        # Consultamos nuevamente la base de datos.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=other_task.id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user_2.id
        assert saved_task.status == "pendiente"

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_update_task_does_not_modify_other_user_data():
    """No permite actualizar tareas ajenas en SQLite."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        other_task = service.create(
            db=db,
            task=Task(
                user_id=user_2.id,
                title="Título original usuario 2",
                estimated_minutes=30,
            ),
        )

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user_1
        )

        client = TestClient(app)

        response = client.patch(
            f"/tasks/{other_task.id}",
            json={"title": "Título modificado sin permiso"},
        )

        assert response.status_code == 404

        # Comprobamos los datos almacenados.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=other_task.id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user_2.id
        assert saved_task.title == "Título original usuario 2"
        assert saved_task.estimated_minutes == 30

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_delete_task_does_not_remove_other_user_data():
    """No permite eliminar tareas ajenas en SQLite."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user_1 = UserDB(name="Usuario 1")
        user_2 = UserDB(name="Usuario 2")

        db.add_all([user_1, user_2])
        db.commit()
        db.refresh(user_1)
        db.refresh(user_2)

        service = TaskService()

        other_task = service.create(
            db=db,
            task=Task(
                user_id=user_2.id,
                title="Tarea privada usuario 2",
                estimated_minutes=30,
            ),
        )

        task_id = other_task.id

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user_1
        )

        client = TestClient(app)

        response = client.delete(
            f"/tasks/{task_id}"
        )

        assert response.status_code == 404

        # Comprobamos que la tarea sigue en SQLite.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=task_id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user_2.id
        assert saved_task.title == "Tarea privada usuario 2"

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_owner_can_complete_own_task():
    """El propietario puede completar su propia tarea."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user = UserDB(name="Usuario propietario")

        db.add(user)
        db.commit()
        db.refresh(user)

        service = TaskService()

        own_task = service.create(
            db=db,
            task=Task(
                user_id=user.id,
                title="Mi tarea pendiente",
                estimated_minutes=30,
            ),
        )

        task_id = own_task.id

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user
        )

        client = TestClient(app)

        response = client.patch(
            f"/tasks/{task_id}/complete"
        )

        assert response.status_code == 200

        # Verificamos el cambio real en SQLite.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=task_id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user.id
        assert saved_task.status == "completada"

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_owner_can_update_own_task():
    """El propietario puede actualizar su propia tarea."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user = UserDB(name="Usuario propietario")

        db.add(user)
        db.commit()
        db.refresh(user)

        service = TaskService()

        own_task = service.create(
            db=db,
            task=Task(
                user_id=user.id,
                title="Título original",
                estimated_minutes=30,
            ),
        )

        task_id = own_task.id

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user
        )

        client = TestClient(app)

        response = client.patch(
            f"/tasks/{task_id}",
            json={
                "title": "Título actualizado",
                "estimated_minutes": 45,
            },
        )

        assert response.status_code == 200

        # Verificamos los cambios directamente en SQLite.
        db.expire_all()

        saved_task = service.get_by_id(
            db=db,
            task_id=task_id,
        )

        assert saved_task is not None
        assert saved_task.user_id == user.id
        assert saved_task.title == "Título actualizado"
        assert saved_task.estimated_minutes == 45

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_owner_can_delete_own_task():
    """El propietario puede eliminar su propia tarea."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        user = UserDB(name="Usuario propietario")

        db.add(user)
        db.commit()
        db.refresh(user)

        service = TaskService()

        own_task = service.create(
            db=db,
            task=Task(
                user_id=user.id,
                title="Mi tarea para eliminar",
                estimated_minutes=30,
            ),
        )

        task_id = own_task.id

        def override_get_db():
            session = TestingSessionLocal()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = (
            lambda: user
        )

        client = TestClient(app)

        response = client.delete(
            f"/tasks/{task_id}"
        )

        assert response.status_code == 200

        # Verificamos que la tarea ya no exista en SQLite.
        db.expire_all()

        from app.models.task_db import TaskDB

        deleted_task = db.get(
            TaskDB,
            task_id,
        )

        assert deleted_task is None

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_user, None
        )

        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
