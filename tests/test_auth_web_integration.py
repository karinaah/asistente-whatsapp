import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.database import Base
from app.config.dependencies import get_db
from app.main import app

# Importar los modelos para registrar sus tablas en Base.metadata
from app.models.user_db import UserDB
from app.models.auth_session_db import AuthSessionDB


@pytest.fixture
def auth_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override

        engine.dispose()


def test_auth_web_pages_available(auth_client):
    login_response = auth_client.get("/auth/login")
    register_response = auth_client.get("/auth/register")

    assert login_response.status_code == 200
    assert register_response.status_code == 200

    assert 'action="/auth/login/form"' in login_response.text
    assert 'action="/auth/register/form"' in register_response.text

    assert 'name="email"' in login_response.text
    assert 'name="password"' in register_response.text

def test_complete_auth_web_flow(auth_client):
    # 1. Registrar un usuario
    register_response = auth_client.post(
        "/auth/register/form",
        data={
            "name": "Usuario Integracion",
            "email": "integracion@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert register_response.status_code == 303
    assert register_response.headers["location"] == "/auth/login"

    # 2. Iniciar sesion
    login_response = auth_client.post(
        "/auth/login/form",
        data={
            "email": "integracion@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303
    assert login_response.headers["location"] == "/web"

    # 3. Comprobar que se genero la cookie
    token = auth_client.cookies.get("aura_auth_token")

    assert token is not None
    assert len(token) > 20

    # 4. Comprobar que la sesion es valida
    from app.services.auth_session_service import AuthSessionService
    from app.config.dependencies import get_db

    db = next(
        app.dependency_overrides[get_db]()
    )

    try:
        session = AuthSessionService().validate_session(
            db=db,
            token=token,
        )

        assert session is not None
    finally:
        db.close()

    # 5. Cerrar sesion
    logout_response = auth_client.post("/auth/logout")

    assert logout_response.status_code == 200
    assert auth_client.cookies.get("aura_auth_token") is None

    # 6. Comprobar que el token anterior ya no funciona
    db = next(
        app.dependency_overrides[get_db]()
    )

    try:
        revoked_session = AuthSessionService().validate_session(
            db=db,
            token=token,
        )

        assert revoked_session is None
    finally:
        db.close()


def test_authenticated_user_can_access_web(auth_client):
    # 1. Registrar usuario
    register_response = auth_client.post(
        "/auth/register/form",
        data={
            "name": "Usuario Web",
            "email": "usuario_web@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert register_response.status_code == 303

    # 2. Iniciar sesion
    login_response = auth_client.post(
        "/auth/login/form",
        data={
            "email": "usuario_web@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303
    assert auth_client.cookies.get("aura_auth_token") is not None

    # 3. Acceder a la pagina principal
    response = auth_client.get(
        "/web",
        follow_redirects=False,
    )

    assert response.status_code == 200


def test_legacy_user_cookie_cannot_access_web(auth_client):
    # Simular una cookie antigua sin autenticacion
    auth_client.cookies.set(
        "aura_user_id",
        "1",
    )

    # Comprobar que no existe una sesion autenticada
    assert auth_client.cookies.get("aura_auth_token") is None

    # Intentar acceder a la pagina principal
    response = auth_client.get(
        "/web",
        follow_redirects=False,
    )

    # La cookie antigua no debe permitir el acceso
    assert response.status_code == 401

def test_web_logout_revokes_real_session(auth_client):

    register_response = auth_client.post(
        "/auth/register/form",
        data={
            "name": "Usuario Logout",
            "email": "logout@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert register_response.status_code == 303

    login_response = auth_client.post(
        "/auth/login/form",
        data={
            "email": "logout@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303

    token = auth_client.cookies.get("aura_auth_token")

    assert token is not None

    protected_paths = [
        "/web",
        "/web/tasks",
        "/web/routines",
        "/web/availability",
        "/web/chat",
    ]

    # Comprobar acceso y presencia del boton.
    for path in protected_paths:

        response = auth_client.get(path)

        assert response.status_code == 200
        assert 'action="/auth/logout/form"' in response.text
        assert "Cerrar sesión" in response.text

    assert auth_client.cookies.get("aura_session_id") is not None

    # Cerrar sesion desde la interfaz web.
    logout_response = auth_client.post(
        "/auth/logout/form",
        follow_redirects=False,
    )

    assert logout_response.status_code == 303
    assert logout_response.headers["location"] == "/auth/login"

    assert auth_client.cookies.get("aura_auth_token") is None
    assert auth_client.cookies.get("aura_session_id") is None

    # Comprobar que todas las pantallas quedan protegidas.
    for path in protected_paths:

        response = auth_client.get(
            path,
            follow_redirects=False,
        )

        assert response.status_code == 401

    # Intentar reutilizar el token revocado.
    auth_client.cookies.set(
        "aura_auth_token",
        token,
    )

    response = auth_client.get(
        "/web",
        follow_redirects=False,
    )

    assert response.status_code == 401

    auth_client.cookies.clear()

    # Comprobar directamente la revocacion en la BD.
    from app.services.auth_session_service import AuthSessionService

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)

    try:

        revoked_session = AuthSessionService().validate_session(
            db=db,
            token=token,
        )

        assert revoked_session is None

    finally:

        db_generator.close()

    # El usuario debe poder iniciar una nueva sesion.
    new_login = auth_client.post(
        "/auth/login/form",
        data={
            "email": "logout@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert new_login.status_code == 303

    new_token = auth_client.cookies.get("aura_auth_token")

    assert new_token is not None
    assert new_token != token

    assert auth_client.get("/web").status_code == 200