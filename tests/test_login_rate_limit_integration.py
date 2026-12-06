from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.config.database import Base
from app.config.dependencies import get_db
from app.config.settings import settings
from app.models.auth_session_db import AuthSessionDB
from app.models.login_attempt_db import LoginAttemptDB
from app.services.user_service import UserService


EMAIL = "rate-limit@example.com"
PASSWORD = "SecurePassword123!"
WRONG_PASSWORD = "IncorrectPassword123!"


@pytest.fixture
def rate_limit_client(monkeypatch):

    monkeypatch.setattr(
        settings,
        "environment",
        "development",
    )

    monkeypatch.setattr(
        settings,
        "login_rate_limit_enabled",
        True,
    )

    monkeypatch.setattr(
        settings,
        "login_max_attempts",
        5,
    )

    monkeypatch.setattr(
        settings,
        "login_ip_max_attempts",
        30,
    )

    monkeypatch.setattr(
        settings,
        "login_window_minutes",
        15,
    )

    monkeypatch.setattr(
        settings,
        "login_block_minutes",
        15,
    )

    engine = create_engine(
        "sqlite://",
        connect_args={
            "check_same_thread": False,
        },
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
    )

    with SessionLocal() as db:

        UserService().register_user(
            db=db,
            email=EMAIL,
            password=PASSWORD,
            name="Rate Limit Test",
        )

    def override_get_db():

        with SessionLocal() as db:
            yield db

    previous_override = app.dependency_overrides.get(
        get_db
    )

    app.dependency_overrides[get_db] = (
        override_get_db
    )

    try:

        with TestClient(app) as client:

            yield client, SessionLocal

    finally:

        if previous_override is None:

            app.dependency_overrides.pop(
                get_db,
                None,
            )

        else:

            app.dependency_overrides[get_db] = (
                previous_override
            )

        engine.dispose()


def api_login(
    client,
    email=EMAIL,
    password=WRONG_PASSWORD,
):

    return client.post(
        "/auth/login",
        json={
            "email": email,
            "password": password,
        },
        follow_redirects=False,
    )


def web_login(
    client,
    email=EMAIL,
    password=WRONG_PASSWORD,
):

    return client.post(
        "/auth/login/form",
        data={
            "email": email,
            "password": password,
        },
        follow_redirects=False,
    )


def exhaust_account_limit(client):

    for _ in range(5):

        response = api_login(client)

        assert response.status_code == 401


def test_api_blocks_sixth_attempt(
    rate_limit_client,
):

    client, _ = rate_limit_client

    exhaust_account_limit(client)

    response = api_login(client)

    assert response.status_code == 429

    assert "Demasiados intentos" in (
        response.json()["detail"]
    )


def test_correct_password_blocked(
    rate_limit_client,
):

    client, _ = rate_limit_client

    exhaust_account_limit(client)

    response = api_login(
        client,
        password=PASSWORD,
    )

    assert response.status_code == 429

    assert "aura_auth_token" not in (
        response.cookies
    )


def test_web_login_rate_limit(
    rate_limit_client,
):

    client, _ = rate_limit_client

    for _ in range(5):

        response = web_login(client)

        assert response.status_code == 401

    response = web_login(client)

    assert response.status_code == 429

    assert "text/html" in (
        response.headers["content-type"]
    )

    assert "Demasiados intentos" in response.text

    assert "login-error" in response.text


def test_api_and_web_share_counter(
    rate_limit_client,
):

    client, _ = rate_limit_client

    for _ in range(3):

        assert api_login(
            client
        ).status_code == 401

    for _ in range(2):

        assert web_login(
            client
        ).status_code == 401

    assert api_login(
        client
    ).status_code == 429

    assert web_login(
        client
    ).status_code == 429


def test_successful_login_resets_account(
    rate_limit_client,
):

    client, _ = rate_limit_client

    for _ in range(4):

        assert api_login(
            client
        ).status_code == 401

    response = api_login(
        client,
        password=PASSWORD,
    )

    assert response.status_code == 200

    assert "aura_auth_token" in (
        response.cookies
    )

    client.cookies.clear()

    for _ in range(5):

        assert api_login(
            client
        ).status_code == 401

    assert api_login(
        client
    ).status_code == 429


def test_unknown_email_is_rate_limited(
    rate_limit_client,
):

    client, _ = rate_limit_client

    unknown_email = "unknown@example.com"

    for _ in range(5):

        response = api_login(
            client,
            email=unknown_email,
        )

        assert response.status_code == 401

    response = api_login(
        client,
        email=unknown_email,
    )

    assert response.status_code == 429


def test_ip_limit_across_multiple_emails(
    rate_limit_client,
):

    client, _ = rate_limit_client

    for index in range(30):

        response = api_login(
            client,
            email=f"unknown{index}@example.com",
        )

        assert response.status_code == 401

    response = api_login(
        client,
        password=PASSWORD,
    )

    assert response.status_code == 429


def test_disabled_rate_limiting(
    rate_limit_client,
    monkeypatch,
):

    client, SessionLocal = rate_limit_client

    monkeypatch.setattr(
        settings,
        "login_rate_limit_enabled",
        False,
    )

    for _ in range(6):

        assert api_login(
            client
        ).status_code == 401

    response = api_login(
        client,
        password=PASSWORD,
    )

    assert response.status_code == 200

    with SessionLocal() as db:

        assert db.query(
            LoginAttemptDB
        ).count() == 0


def test_blocked_request_skips_authentication(
    rate_limit_client,
):

    client, _ = rate_limit_client

    exhaust_account_limit(client)

    with patch(
        "app.api.auth.UserService.authenticate_user"
    ) as authenticate:

        assert api_login(
            client
        ).status_code == 429

        assert web_login(
            client
        ).status_code == 429

        authenticate.assert_not_called()


def test_retry_after_header(
    rate_limit_client,
):

    client, _ = rate_limit_client

    exhaust_account_limit(client)

    for response in [
        api_login(client),
        web_login(client),
    ]:

        assert response.status_code == 429

        assert "Retry-After" in (
            response.headers
        )

        retry_after = int(
            response.headers["Retry-After"]
        )

        assert 0 < retry_after <= 900

        assert response.headers[
            "Cache-Control"
        ] == "no-store"


def test_blocked_request_creates_no_session(
    rate_limit_client,
):

    client, SessionLocal = rate_limit_client

    exhaust_account_limit(client)

    response = api_login(
        client,
        password=PASSWORD,
    )

    assert response.status_code == 429

    with SessionLocal() as db:

        assert db.query(
            AuthSessionDB
        ).count() == 0


def test_email_normalization_across_endpoints(
    rate_limit_client,
):

    client, _ = rate_limit_client

    for _ in range(5):

        response = api_login(
            client,
            email=f"  {EMAIL.upper()}  ",
        )

        assert response.status_code == 401

    response = web_login(
        client,
        email=EMAIL,
    )

    assert response.status_code == 429