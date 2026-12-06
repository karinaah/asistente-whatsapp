import importlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.database import Base
from app.config.dependencies import get_db
from app.config.settings import settings
from app.services.user_service import UserService

import app.main as main_module


@pytest.fixture
def production_client(monkeypatch):
    original_environment = settings.environment

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    try:
        with TestingSessionLocal() as db:
            UserService().register_user(
                db=db,
                email="private@example.com",
                password="SecurePassword123!",
                name="Usuario Privado",
            )

        monkeypatch.setattr(
            settings,
            "environment",
            "production",
        )
        monkeypatch.setattr(
            settings,
            "public_origin",
            "https://testserver",
        )
        monkeypatch.setattr(
            settings,
            "login_client_ip_source",
            "cloudflare",
        )
        production_app = importlib.reload(main_module).app

        production_app.dependency_overrides[get_db] = (
            override_get_db
        )

        with TestClient(
            production_app,
            base_url="https://testserver",
            headers={
                "Origin": "https://testserver",
                "CF-Connecting-IP": "203.0.113.10",
            },
        ) as client:
            yield client

    finally:
        monkeypatch.setattr(
            settings,
            "environment",
            original_environment,
        )

        importlib.reload(main_module)
        engine.dispose()


def test_production_settings(monkeypatch):
    monkeypatch.setattr(
        settings,
        "environment",
        "production",
    )

    assert settings.is_production is True
    assert settings.public_registration_enabled is False
    assert settings.experimental_api_enabled is False
    assert settings.cookie_secure is True


def test_development_settings(monkeypatch):
    monkeypatch.setattr(
        settings,
        "environment",
        "development",
    )

    assert settings.is_production is False
    assert settings.public_registration_enabled is True
    assert settings.experimental_api_enabled is True
    assert settings.cookie_secure is False


def test_production_health_check(production_client):
    response = production_client.get("/")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["environment"] == "production"


def test_production_login_available(production_client):
    response = production_client.get("/auth/login")

    assert response.status_code == 200
    assert 'action="/auth/login/form"' in response.text
    assert 'href="/auth/register"' not in response.text


def test_production_registration_page_disabled(
    production_client,
):
    response = production_client.get("/auth/register")

    assert response.status_code == 404


def test_production_registration_api_disabled(
    production_client,
):
    response = production_client.post(
        "/auth/register",
        json={
            "email": "blocked@example.com",
            "password": "SecurePassword123!",
            "name": "Blocked",
        },
    )

    assert response.status_code == 404


def test_production_registration_form_disabled(
    production_client,
):
    response = production_client.post(
        "/auth/register/form",
        data={
            "email": "blocked@example.com",
            "password": "SecurePassword123!",
            "name": "Blocked",
        },
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/docs",
        "/redoc",
        "/openapi.json",
    ],
)
def test_production_documentation_disabled(
    production_client,
    path,
):
    response = production_client.get(path)

    assert response.status_code == 404


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/adaptive-profile"),
        ("POST", "/adaptive-profile/rebuild"),
        ("POST", "/assistant/chat"),
        ("POST", "/assistant/process"),
        ("POST", "/decision/recommend"),
        ("GET", "/explanations/adaptive-profile"),
        ("GET", "/explanations/learning"),
        ("POST", "/explanations/planning"),
        ("POST", "/explanations/recommendation"),
        ("POST", "/human-state"),
        ("GET", "/human-state/latest"),
        ("POST", "/planner/create"),
        ("POST", "/planner/create-adaptive"),
        ("POST", "/planner/create-from-db"),
        ("GET", "/recommendation-history"),
        ("POST", "/task-executions"),
        ("GET", "/task-executions"),
        ("GET", "/tasks/"),
        ("POST", "/tasks/"),
        ("POST", "/tasks/extract"),
        ("DELETE", "/tasks/1"),
        ("GET", "/tasks/1"),
        ("PATCH", "/tasks/1"),
        ("PATCH", "/tasks/1/complete"),
    ],
)
def test_production_experimental_routes_not_registered(
    production_client,
    method,
    path,
):
    response = production_client.request(
        method,
        path,
        follow_redirects=False,
    )

    assert response.status_code == 404, (
        f"{method} {path} should not be available "
        f"in production. Status: {response.status_code}"
    )

@pytest.mark.parametrize(
    "path",
    [
        "/web",
        "/web/tasks",
        "/web/chat",
        "/web/routines",
        "/web/availability",
    ],
)
def test_production_web_requires_authentication(
    production_client,
    path,
):
    response = production_client.get(path)

    assert response.status_code == 401


def test_production_invalid_login(production_client):
    response = production_client.post(
        "/auth/login/form",
        data={
            "email": "private@example.com",
            "password": "incorrect-password",
        },
    )

    assert response.status_code == 401
    assert 'href="/auth/register"' not in response.text


def test_production_authenticated_web_flow(
    production_client,
):
    response = production_client.post(
        "/auth/login/form",
        data={
            "email": "private@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/web"

    cookie = response.headers["set-cookie"].lower()

    assert "aura_auth_token=" in cookie
    assert "secure" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie

    web_response = production_client.get("/web")

    assert web_response.status_code == 200

    chat_response = production_client.get("/web/chat")

    assert chat_response.status_code == 200

    chat_cookie = chat_response.headers["set-cookie"].lower()

    assert "aura_session_id=" in chat_cookie
    assert "secure" in chat_cookie
    assert "httponly" in chat_cookie
    assert "samesite=lax" in chat_cookie

    logout_response = production_client.post("/auth/logout")

    assert logout_response.status_code == 200

    protected_response = production_client.get("/web")

    assert protected_response.status_code == 401

@pytest.mark.parametrize(
    "path",
    [
        "/auth/login/form",
        "/auth/logout",
        "/web/tasks/create",
        "/web/chat",
        "/web/replan",
    ],
)
def test_production_blocks_cross_origin_requests(
    production_client,
    path,
):
    response = production_client.post(
        path,
        headers={
            "Origin": "https://external.example.com",
        },
    )

    assert response.status_code == 403


def test_production_blocks_missing_origin(
    production_client,
):
    production_client.headers.pop("origin", None)

    response = production_client.post(
        "/auth/logout",
    )

    assert response.status_code == 403


def test_production_blocks_null_origin(
    production_client,
):
    response = production_client.post(
        "/auth/logout",
        headers={"Origin": "null"},
    )

    assert response.status_code == 403


def test_production_accepts_same_origin(
    production_client,
):
    response = production_client.post(
        "/auth/logout",
        headers={
            "Origin": "https://testserver",
        },
    )

    assert response.status_code == 200


def test_production_accepts_same_origin_referer(
    production_client,
):
    production_client.headers.pop("origin", None)

    response = production_client.post(
        "/auth/logout",
        headers={
            "Referer": "https://testserver/web",
        },
    )

    assert response.status_code == 200


def test_production_blocks_external_referer(
    production_client,
):
    production_client.headers.pop("origin", None)

    response = production_client.post(
        "/auth/logout",
        headers={
            "Referer": "https://external.example.com/",
        },
    )

    assert response.status_code == 403


def test_production_blocks_unconfigured_origin(
    production_client,
    monkeypatch,
):
    monkeypatch.setattr(
        settings,
        "public_origin",
        "",
    )

    response = production_client.post(
        "/auth/logout",
    )

    assert response.status_code == 403

def test_production_chat_post_requires_authentication(
    production_client,
):
    response = production_client.post(
        "/web/chat",
        data={"message": "Hola AURA"},
        follow_redirects=False,
    )

    assert response.status_code == 401

def test_production_web_logout(production_client):

    login_response = production_client.post(
        "/auth/login/form",
        data={
            "email": "private@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303

    token = production_client.cookies.get(
        "aura_auth_token"
    )

    assert token is not None

    chat_response = production_client.get("/web/chat")

    assert chat_response.status_code == 200

    assert production_client.cookies.get(
        "aura_session_id"
    ) is not None

    logout_response = production_client.post(
        "/auth/logout/form",
        follow_redirects=False,
    )

    assert logout_response.status_code == 303

    assert (
        logout_response.headers["location"]
        == "/auth/login"
    )

    assert (
        logout_response.headers["cache-control"]
        == "no-store"
    )

    cookie_headers = logout_response.headers.get_list(
        "set-cookie"
    )

    for cookie_name in [
        "aura_auth_token",
        "aura_session_id",
    ]:

        cookie_header = next(
            header.lower()
            for header in cookie_headers
            if header.startswith(f"{cookie_name}=")
        )

        assert "max-age=0" in cookie_header
        assert "secure" in cookie_header.split("; ")
        assert "httponly" in cookie_header
        assert "samesite=lax" in cookie_header

    assert production_client.cookies.get(
        "aura_auth_token"
    ) is None

    assert production_client.cookies.get(
        "aura_session_id"
    ) is None

    assert production_client.get("/web").status_code == 401

    # El token revocado tampoco debe funcionar.
    production_client.cookies.set(
        "aura_auth_token",
        token,
    )

    assert production_client.get("/web").status_code == 401

@pytest.mark.parametrize(
    "origin",
    [
        "https://external.example.com",
        "null",
        None,
    ],
)
def test_production_web_logout_blocks_invalid_origin(
    production_client,
    origin,
):

    login_response = production_client.post(
        "/auth/login/form",
        data={
            "email": "private@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert login_response.status_code == 303

    token = production_client.cookies.get(
        "aura_auth_token"
    )

    assert token is not None

    production_client.headers.pop("origin", None)
    production_client.headers.pop("referer", None)

    headers = {}

    if origin is not None:
        headers["Origin"] = origin

    response = production_client.post(
        "/auth/logout/form",
        headers=headers,
        follow_redirects=False,
    )

    assert response.status_code == 403

    # El intento externo no debe cerrar la sesion.
    assert production_client.cookies.get(
        "aura_auth_token"
    ) == token

    assert production_client.get("/web").status_code == 200

@pytest.mark.parametrize(
    "path, payload_type",
    [
        ("/auth/login", "json"),
        ("/auth/login/form", "data"),
    ],
)
def test_production_rate_limit_ignores_spoofed_ip(
    production_client,
    monkeypatch,
    path,
    payload_type,
):

    monkeypatch.setattr(
        settings, "login_rate_limit_enabled", True
    )
    monkeypatch.setattr(
        settings, "login_max_attempts", 5
    )
    monkeypatch.setattr(
        settings, "login_ip_max_attempts", 30
    )
    monkeypatch.setattr(
        settings, "login_window_minutes", 15
    )
    monkeypatch.setattr(
        settings, "login_block_minutes", 15
    )

    payload = {
        "email": "private@example.com",
        "password": "incorrect-password",
    }

    for attempt in range(1, 6):

        response = production_client.post(
            path,
            headers={
                "X-Forwarded-For": f"192.0.2.{attempt}",
            },
            **{payload_type: payload},
            follow_redirects=False,
        )

        assert response.status_code == 401

    response = production_client.post(
        path,
        headers={
            "X-Forwarded-For": "192.0.2.100",
        },
        **{payload_type: payload},
        follow_redirects=False,
    )

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0

@pytest.mark.parametrize(
    "path, payload_type",
    [
        ("/auth/login", "json"),
        ("/auth/login/form", "data"),
    ],
)
def test_production_login_rejects_missing_client_ip(
    production_client,
    path,
    payload_type,
):

    production_client.headers.pop(
        "cf-connecting-ip", None
    )

    payload = {
        "email": "private@example.com",
        "password": "SecurePassword123!",
    }

    response = production_client.post(
        path,
        headers={
            "X-Forwarded-For": "192.0.2.123",
        },
        **{payload_type: payload},
        follow_redirects=False,
    )

    assert response.status_code == 403

    assert production_client.cookies.get(
        "aura_auth_token"
    ) is None

@pytest.mark.parametrize(
    "invalid_ip",
    [
        "",
        "invalid-ip",
        "192.0.2.1,192.0.2.2",
    ],
)
def test_production_login_rejects_invalid_client_ip(
    production_client,
    invalid_ip,
):

    response = production_client.post(
        "/auth/login/form",
        headers={
            "CF-Connecting-IP": invalid_ip,
        },
        data={
            "email": "private@example.com",
            "password": "SecurePassword123!",
        },
        follow_redirects=False,
    )

    assert response.status_code == 403

    assert production_client.cookies.get(
        "aura_auth_token"
    ) is None

def test_production_rate_limit_isolates_client_ips(
    production_client,
    monkeypatch,
):

    monkeypatch.setattr(
        settings, "login_rate_limit_enabled", True
    )
    monkeypatch.setattr(
        settings, "login_max_attempts", 5
    )
    monkeypatch.setattr(
        settings, "login_ip_max_attempts", 30
    )
    monkeypatch.setattr(
        settings, "login_window_minutes", 15
    )
    monkeypatch.setattr(
        settings, "login_block_minutes", 15
    )

    payload = {
        "email": "private@example.com",
        "password": "incorrect-password",
    }

    for _ in range(5):

        response = production_client.post(
            "/auth/login",
            json=payload,
            headers={
                "CF-Connecting-IP": "203.0.113.10",
            },
        )

        assert response.status_code == 401

    blocked_response = production_client.post(
        "/auth/login",
        json=payload,
        headers={
            "CF-Connecting-IP": "203.0.113.10",
        },
    )

    assert blocked_response.status_code == 429

    other_client_response = production_client.post(
        "/auth/login",
        json=payload,
        headers={
            "CF-Connecting-IP": "203.0.113.20",
        },
    )

    assert other_client_response.status_code == 401