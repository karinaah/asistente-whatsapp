import os

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import pytest

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config.settings import settings
from app.models.login_attempt_db import LoginAttemptDB
from app.services.login_rate_limit_service import (
    LoginRateLimitService,
)


pytestmark = pytest.mark.postgres

NOW = datetime(2026, 12, 5, 20, 0)

EMAIL = "concurrent@example.com"
IP = "192.0.2.10"

MAX_WORKERS = 5


@pytest.fixture(scope="module")
def postgres_engine():

    url = os.getenv("AURA_TEST_DATABASE_URL")

    if not url:
        pytest.skip(
            "AURA_TEST_DATABASE_URL no configurada"
        )

    if not url.startswith("postgresql+psycopg://"):
        pytest.fail(
            "La URL debe utilizar PostgreSQL con psycopg 3"
        )

    schema = f"aura_test_{uuid4().hex}"

    admin_engine = create_engine(
        url,
        connect_args={
            "sslmode": "require",
            "connect_timeout": 15,
        },
    )

    engine = None
    schema_created = False

    try:

        with admin_engine.begin() as connection:

            connection.execute(
                text(f'CREATE SCHEMA "{schema}"')
            )

        schema_created = True

        engine = create_engine(
            url,
            pool_size=MAX_WORKERS,
            max_overflow=0,
            pool_timeout=60,
            connect_args={
                "sslmode": "require",
                "connect_timeout": 15,
                "options": (
                    f"-c search_path={schema} "
                    "-c statement_timeout=30000 "
                    "-c lock_timeout=15000"
                ),
            },
        )

        with engine.connect() as connection:

            current_schema = connection.execute(
                text("SELECT current_schema()")
            ).scalar_one()

            assert current_schema == schema

        LoginAttemptDB.__table__.create(
            bind=engine
        )

        yield engine

    finally:

        if engine is not None:
            engine.dispose()

        try:

            if schema_created:

                with admin_engine.begin() as connection:

                    connection.execute(
                        text(
                            f'DROP SCHEMA "{schema}" CASCADE'
                        )
                    )

        finally:

            admin_engine.dispose()


@pytest.fixture
def session_factory(
    postgres_engine,
    monkeypatch,
):

    configuration = {
        "login_rate_limit_enabled": True,
        "login_max_attempts": 5,
        "login_ip_max_attempts": 30,
        "login_window_minutes": 15,
        "login_block_minutes": 15,
    }

    for key, value in configuration.items():

        monkeypatch.setattr(
            settings,
            key,
            value,
        )

    with postgres_engine.begin() as connection:

        connection.execute(
            LoginAttemptDB.__table__.delete()
        )

    return sessionmaker(
        bind=postgres_engine,
        autoflush=False,
    )


def execute_concurrent_attempts(
    session_factory,
    requests,
):

    def execute_batch(batch):

        barrier = Barrier(len(batch))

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
            max_workers=len(batch)
        ) as executor:

            return list(
                executor.map(worker, batch)
            )

    results = []

    for start in range(
        0,
        len(requests),
        MAX_WORKERS,
    ):

        batch = requests[
            start:start + MAX_WORKERS
        ]

        results.extend(
            execute_batch(batch)
        )

    return results


def test_postgres_concurrent_account_limit(
    session_factory,
):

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

    assert len({
        result.reservation_id
        for result in allowed
    }) == 5


def test_postgres_concurrent_ip_limit(
    session_factory,
):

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


def test_postgres_concurrent_different_ips(
    session_factory,
):

    requests = []

    for _ in range(10):

        requests.extend([
            (EMAIL, "192.0.2.10"),
            (EMAIL, "192.0.2.20"),
        ])

    results = execute_concurrent_attempts(
        session_factory,
        requests,
    )

    assert sum(
        result.allowed
        for result in results[::2]
    ) == 5

    assert sum(
        result.allowed
        for result in results[1::2]
    ) == 5


def test_postgres_concurrent_counter_consistency(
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

            if key.startswith("account:"):

                assert counter.reservation_id
                assert counter.blocked_until is not None

            else:

                assert counter.blocked_until is None


def test_postgres_rejects_old_reservation(
    session_factory,
):

    service = LoginRateLimitService()

    with session_factory() as db:

        old_reservation = service.reserve_attempt(
            db=db,
            email=EMAIL,
            client_ip=IP,
            now=NOW,
        )

        assert service.reset_account(
            db=db,
            email=EMAIL,
            client_ip=IP,
            reservation=old_reservation,
            now=NOW,
        ) is True

    with session_factory() as db:

        new_reservation = service.reserve_attempt(
            db=db,
            email=EMAIL,
            client_ip=IP,
            now=NOW,
        )

    assert (
        old_reservation.reservation_id
        != new_reservation.reservation_id
    )

    with session_factory() as db:

        assert service.reset_account(
            db=db,
            email=EMAIL,
            client_ip=IP,
            reservation=old_reservation,
            now=NOW,
        ) is False

        counter = db.get(
            LoginAttemptDB,
            new_reservation.account_key,
        )

        assert counter.attempt_count == 1

        assert (
            counter.reservation_id
            == new_reservation.reservation_id
        )

        assert service.reset_account(
            db=db,
            email=EMAIL,
            client_ip=IP,
            reservation=new_reservation,
            now=NOW,
        ) is True