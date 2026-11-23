
from fastapi.testclient import TestClient

from app.main import app
from unittest.mock import Mock

from app.config.auth_dependencies import get_current_user
from app.config.dependencies import get_db
from app.config.service_dependencies import get_task_service

def test_get_tasks_requires_authentication():
    """No permitir consultar tareas sin iniciar sesión."""

    client = TestClient(app)

    response = client.get("/tasks/")

    assert response.status_code == 401



import pytest


@pytest.mark.parametrize(
    "method,path,json_body",
    [
        ("GET", "/tasks/1", None),
        ("PATCH", "/tasks/1/complete", None),
        ("DELETE", "/tasks/1", None),
        ("PATCH", "/tasks/1", {}),
        ("POST", "/tasks/", {}),
        ("POST", "/tasks/extract", {}),
    ],
)
def test_tasks_routes_require_authentication(
    method,
    path,
    json_body,
):
    client = TestClient(app)

    response = client.request(
        method=method,
        url=path,
        json=json_body,
    )

    assert response.status_code == 401



def test_create_task_uses_authenticated_user_id():
    """La tarea debe pertenecer al usuario autenticado."""

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    def fake_create(db, task):
        assert db is fake_db
        assert task.user_id == 10

        return task.model_copy(update={"id": 1})

    fake_task_service.create.side_effect = fake_create

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.post(
            "/tasks/",
            json={
                "title": "Tarea privada",
                "estimated_minutes": 30,
                "user_id": 999,
            },
        )

        assert response.status_code == 201
        assert response.json()["user_id"] == 10
        assert response.json()["id"] == 1

        fake_task_service.create.assert_called_once()

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )



def test_get_task_by_id_rejects_other_user():
    """Un usuario no puede consultar tareas ajenas."""

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    other_user_task = Mock()
    other_user_task.id = 25
    other_user_task.user_id = 999

    fake_task_service.get_by_id.return_value = (
        other_user_task
    )

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.get("/tasks/25")

        assert response.status_code == 404

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )



def test_get_task_by_id_allows_owner():
    """El propietario puede consultar su propia tarea."""

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    from app.models.task import Task

    own_task = Task(
        id=25,
        user_id=10,
        title="Mi tarea privada",
        estimated_minutes=30,
    )

    fake_task_service.get_by_id.return_value = own_task

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.get("/tasks/25")

        assert response.status_code == 200
        assert response.json()["id"] == 25
        assert response.json()["user_id"] == 10
        assert response.json()["title"] == "Mi tarea privada"

        fake_task_service.get_by_id.assert_called_once_with(
            db=fake_db,
            task_id=25,
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )



def test_complete_task_rejects_other_user():
    """No permite completar tareas de otro usuario."""

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    from app.models.task import Task

    other_user_task = Task(
        id=25,
        user_id=999,
        title="Tarea de otro usuario",
        estimated_minutes=30,
    )

    fake_task_service.get_by_id.return_value = (
        other_user_task
    )

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.patch(
            "/tasks/25/complete"
        )

        assert response.status_code == 404

        fake_task_service.mark_completed.assert_not_called()

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(
            get_db, None
        )
        app.dependency_overrides.pop(
            get_task_service, None
        )


def test_complete_task_allows_owner():
    """El propietario puede completar su tarea."""

    from app.models.task import Task, TaskStatus

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    own_task = Task(
        id=25,
        user_id=10,
        title="Mi tarea",
        estimated_minutes=30,
    )

    completed_task = own_task.model_copy(
        update={"status": TaskStatus.completed}
    )

    fake_task_service.get_by_id.return_value = own_task
    fake_task_service.mark_completed.return_value = (
        completed_task
    )

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.patch(
            "/tasks/25/complete"
        )

        assert response.status_code == 200
        assert response.json()["id"] == 25
        assert response.json()["user_id"] == 10
        assert response.json()["status"] == "completada"

        fake_task_service.mark_completed.assert_called_once_with(
            db=fake_db,
            task_id=25,
            user_id=10,
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )



def test_update_task_rejects_other_user():
    """No permite actualizar tareas de otro usuario."""

    from app.models.task import Task

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    other_user_task = Task(
        id=25,
        user_id=999,
        title="Tarea privada",
        estimated_minutes=30,
    )

    fake_task_service.get_by_id.return_value = (
        other_user_task
    )

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.patch(
            "/tasks/25",
            json={"title": "Título modificado"},
        )

        assert response.status_code == 404

        fake_task_service.update.assert_not_called()

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )


def test_update_task_allows_owner():
    """El propietario puede actualizar su tarea."""

    from app.models.task import Task

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    own_task = Task(
        id=25,
        user_id=10,
        title="Título original",
        estimated_minutes=30,
    )

    updated_task = own_task.model_copy(
        update={"title": "Título actualizado"}
    )

    fake_task_service.get_by_id.return_value = own_task
    fake_task_service.update.return_value = updated_task

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.patch(
            "/tasks/25",
            json={"title": "Título actualizado"},
        )

        assert response.status_code == 200
        assert response.json()["id"] == 25
        assert response.json()["user_id"] == 10
        assert response.json()["title"] == "Título actualizado"

        fake_task_service.update.assert_called_once()

        call_kwargs = (
            fake_task_service.update.call_args.kwargs
        )

        assert call_kwargs["db"] is fake_db
        assert call_kwargs["task_id"] == 25
        assert call_kwargs["user_id"] == 10
        assert (
            call_kwargs["request"].title
            == "Título actualizado"
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )



def test_delete_task_rejects_other_user():
    """No permite eliminar tareas de otro usuario."""

    from app.models.task import Task

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    other_user_task = Task(
        id=25,
        user_id=999,
        title="Tarea privada",
        estimated_minutes=30,
    )

    fake_task_service.get_by_id.return_value = (
        other_user_task
    )

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.delete("/tasks/25")

        assert response.status_code == 404

        fake_task_service.delete.assert_not_called()

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(
            get_db, None
        )
        app.dependency_overrides.pop(
            get_task_service, None
        )


def test_delete_task_allows_owner():
    """El propietario puede eliminar su propia tarea."""

    from app.models.task import Task

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    own_task = Task(
        id=25,
        user_id=10,
        title="Mi tarea privada",
        estimated_minutes=30,
    )

    fake_task_service.get_by_id.return_value = own_task
    fake_task_service.delete.return_value = True

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.delete("/tasks/25")

        assert response.status_code == 200
        assert response.json() == {
            "message": "Tarea eliminada correctamente",
            "task_id": 25,
        }

        fake_task_service.delete.assert_called_once_with(
            db=fake_db,
            task_id=25,
            user_id=10,
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )


def test_get_task_by_id_returns_404_when_missing():
    """Una tarea inexistente debe devolver 404."""

    authenticated_user = Mock()
    authenticated_user.id = 10

    fake_db = Mock()
    fake_task_service = Mock()

    fake_task_service.get_by_id.return_value = None

    app.dependency_overrides[get_current_user] = (
        lambda: authenticated_user
    )
    app.dependency_overrides[get_db] = lambda: fake_db
    app.dependency_overrides[get_task_service] = (
        lambda: fake_task_service
    )

    try:
        client = TestClient(app)

        response = client.get("/tasks/99999")

        assert response.status_code == 404

        fake_task_service.get_by_id.assert_called_once_with(
            db=fake_db,
            task_id=99999,
        )

    finally:
        app.dependency_overrides.pop(
            get_current_user, None
        )
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_task_service, None
        )
