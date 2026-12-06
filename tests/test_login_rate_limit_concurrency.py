from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.settings import settings
from app.models.login_attempt_db import LoginAttemptDB
from app.services.login_rate_limit_service import (
    LoginRateLimitService,
)


NOW = datetime(2026, 12, 5, 20, 0)

EMAIL = "concurrent@example.com"
IP = "192.0.2.10"


@pytest.fixture
def session_factory(tmp_path, monkeypatch):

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

    database_path = tmp_path / "concurrency.db"

    engine = create_engine(
        f"sqlite:///{database_path.as_posix()}",
        connect_args={
            "check_same_thread": False,
            "timeout": 30,
        },
    )

    LoginAttemptDB.__table__.create(
        bind=engine,
    )

    factory = sessionmaker(
        bind=engine,
        autoflush=False,
    )

    yield factory

    engine.dispose()


def execute_concurrent_attempts(
    session_factory,
    requests,
):

    barrier = Barrier(len(requests))

    def worker(request):

        email, ip = request

        with session_factory() as db:

            service = LoginRateLimitService()

            barrier.wait(timeout=30)

            return service.reserve_attempt(
                db=db,
                email=email,
                client_ip=ip,
                now=NOW,
            )

    with ThreadPoolExecutor(
        max_workers=len(requests)
    ) as executor:

        return list(
            executor.map(worker, requests)
        )


def test_concurrent_account_limit(session_factory):

    requests = [
        (EMAIL, IP)
        for _ in range(20)
    ]

    results = execute_concurrent_attempts(
        session_factory,
        requests,
    )

    allowed = [
        result
        for result in results
        if result.allowed
    ]

    blocked = [
        result
        for result in results
        if not result.allowed
    ]

    assert len(allowed) == 5
    assert len(blocked) == 15

    assert all(
        result.retry_after == 900
        for result in blocked
    )


def test_concurrent_ip_limit(session_factory):

    requests = [
        (f"user{index}@example.com", IP)
        for index in range(40)
    ]

    results = execute_concurrent_attempts(
        session_factory,
        requests,
    )

    assert sum(
        result.allowed
        for result in results
    ) == 30

    assert sum(
        not result.allowed
        for result in results
    ) == 10


def test_concurrent_different_ips(session_factory):

    requests = [
        (EMAIL, "192.0.2.10")
        for _ in range(10)
    ] + [
        (EMAIL, "192.0.2.20")
        for _ in range(10)
    ]

    results = execute_concurrent_attempts(
        session_factory,
        requests,
    )

    assert sum(
        result.allowed
        for result in results[:10]
    ) == 5

    assert sum(
        result.allowed
        for result in results[10:]
    ) == 5


def test_concurrent_counter_consistency(
    session_factory,
):

    requests = [
        (EMAIL, IP)
        for _ in range(20)
    ]

    execute_concurrent_attempts(
        session_factory,
        requests,
    )

    service = LoginRateLimitService()

    keys = service.build_keys(
        email=EMAIL,
        client_ip=IP,
    )

    with session_factory() as db:

        counters = db.query(
            LoginAttemptDB
        ).all()

        assert len(counters) == 2

        for key in keys:

            counter = db.get(
                LoginAttemptDB,
                key,
            )

            assert counter is not None
            assert counter.attempt_count == 5