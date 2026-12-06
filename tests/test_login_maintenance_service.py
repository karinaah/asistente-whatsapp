import asyncio

from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.database import Base
from app.config.settings import settings
from app.models.login_attempt_db import LoginAttemptDB

from app.services.login_rate_limit_service import (
    LoginRateLimitService,
)

from app.services.login_maintenance_service import (
    LoginMaintenanceService,
)


NOW = datetime(2026, 12, 5, 22, 0)


@pytest.fixture
def db(monkeypatch):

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

    monkeypatch.setattr(
        settings, "login_retention_hours", 24
    )

    engine = create_engine(
        "sqlite://",
        connect_args={
            "check_same_thread": False,
        },
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    SessionLocal = sessionmaker(bind=engine)

    try:

        with SessionLocal() as session:

            yield session

    finally:

        engine.dispose()


def create_counter(
    db,
    key,
    age_hours,
    blocked_until=None,
):

    timestamp = NOW - timedelta(
        hours=age_hours
    )

    counter = LoginAttemptDB(
        key=key,
        attempt_count=3,
        window_started_at=timestamp,
        updated_at=timestamp,
        blocked_until=blocked_until,
    )

    db.add(counter)
    db.commit()

    return counter


def test_cleanup_removes_old_counters(db):

    create_counter(
        db,
        key="account:old",
        age_hours=48,
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 1

    assert db.query(
        LoginAttemptDB
    ).count() == 0


def test_cleanup_preserves_recent_counters(db):

    create_counter(
        db,
        key="account:recent",
        age_hours=2,
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0

    assert db.query(
        LoginAttemptDB
    ).count() == 1


def test_cleanup_preserves_active_blocks(db):

    create_counter(
        db,
        key="account:blocked",
        age_hours=48,
        blocked_until=NOW + timedelta(minutes=10),
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0

    assert db.get(
        LoginAttemptDB,
        "account:blocked",
    ) is not None


def test_cleanup_removes_expired_blocks(db):

    create_counter(
        db,
        key="account:expired",
        age_hours=48,
        blocked_until=NOW - timedelta(hours=1),
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 1


def test_cleanup_respects_extended_window(
    db,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_window_minutes",
        2880,
    )

    create_counter(
        db,
        key="account:extended",
        age_hours=30,
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0


def test_cleanup_respects_extended_block(
    db,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_block_minutes",
        2880,
    )

    create_counter(
        db,
        key="account:extended-block",
        age_hours=30,
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0


def test_cleanup_mixed_counters(db):

    create_counter(
        db,
        key="account:old",
        age_hours=48,
    )

    create_counter(
        db,
        key="ip:old",
        age_hours=72,
    )

    create_counter(
        db,
        key="account:recent",
        age_hours=1,
    )

    create_counter(
        db,
        key="account:blocked",
        age_hours=48,
        blocked_until=NOW + timedelta(minutes=5),
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 2

    remaining = {
        counter.key
        for counter in db.query(
            LoginAttemptDB
        ).all()
    }

    assert remaining == {
        "account:recent",
        "account:blocked",
    }


def test_cleanup_retention_boundary(db):

    create_counter(
        db,
        key="account:boundary",
        age_hours=24,
    )

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0


def test_cleanup_is_idempotent(db):

    create_counter(
        db,
        key="account:old",
        age_hours=48,
    )

    service = LoginRateLimitService()

    assert service.cleanup_expired(
        db=db,
        now=NOW,
    ) == 1

    assert service.cleanup_expired(
        db=db,
        now=NOW,
    ) == 0


def test_cleanup_empty_database(db):

    deleted = (
        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )
    )

    assert deleted == 0


def test_cleanup_invalid_retention(
    db,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_retention_hours",
        0,
    )

    with pytest.raises(ValueError):

        LoginRateLimitService().cleanup_expired(
            db=db,
            now=NOW,
        )


def test_cleanup_rolls_back_on_error(db):

    create_counter(
        db,
        key="account:old",
        age_hours=48,
    )

    service = LoginRateLimitService()

    original_delete = (
        service.repository.delete_expired
    )

    def delete_then_fail(**kwargs):

        original_delete(**kwargs)

        raise RuntimeError(
            "Simulated database error"
        )

    with patch.object(
        service.repository,
        "delete_expired",
        side_effect=delete_then_fail,
    ):

        with pytest.raises(RuntimeError):

            service.cleanup_expired(
                db=db,
                now=NOW,
            )

    assert db.get(
        LoginAttemptDB,
        "account:old",
    ) is not None


def test_maintenance_uses_independent_session():

    mock_db = MagicMock()

    with patch(
        "app.services.login_maintenance_service.SessionLocal"
    ) as session_factory:

        session_factory.return_value.__enter__.return_value = (
            mock_db
        )

        with patch(
            "app.services.login_maintenance_service."
            "LoginRateLimitService.cleanup_expired",
            return_value=3,
        ) as cleanup:

            result = (
                LoginMaintenanceService().cleanup_once()
            )

    assert result == 3

    cleanup.assert_called_once_with(
        db=mock_db
    )

    session_factory.return_value.__exit__.assert_called_once()


def test_periodic_maintenance_runs_immediately(
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_cleanup_interval_minutes",
        60,
    )

    async def scenario():

        stop_event = asyncio.Event()

        service = LoginMaintenanceService()

        with patch.object(
            service,
            "cleanup_once",
            return_value=0,
        ) as cleanup:

            task = asyncio.create_task(
                service.run_periodically(
                    stop_event=stop_event,
                )
            )

            try:

                async def wait_for_cleanup():

                    while cleanup.call_count == 0:

                        await asyncio.sleep(0.01)

                await asyncio.wait_for(
                    wait_for_cleanup(),
                    timeout=2,
                )

            finally:

                stop_event.set()

                await asyncio.wait_for(
                    task,
                    timeout=2,
                )

            cleanup.assert_called_once()

    asyncio.run(scenario())


def test_periodic_maintenance_recovers_after_error(
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_cleanup_interval_minutes",
        0.001,
    )

    async def scenario():

        stop_event = asyncio.Event()

        service = LoginMaintenanceService()

        with patch.object(
            service,
            "cleanup_once",
            side_effect=[
                RuntimeError("Temporary error"),
                0,
            ],
        ) as cleanup:

            task = asyncio.create_task(
                service.run_periodically(
                    stop_event=stop_event,
                )
            )

            try:

                async def wait_for_retry():

                    while cleanup.call_count < 2:

                        await asyncio.sleep(0.005)

                await asyncio.wait_for(
                    wait_for_retry(),
                    timeout=2,
                )

            finally:

                stop_event.set()

                await asyncio.wait_for(
                    task,
                    timeout=2,
                )

            assert cleanup.call_count >= 2

    asyncio.run(scenario())


def test_periodic_maintenance_invalid_interval(
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_cleanup_interval_minutes",
        0,
    )

    async def scenario():

        service = LoginMaintenanceService()

        with patch.object(
            service,
            "cleanup_once",
        ) as cleanup:

            await asyncio.wait_for(
                service.run_periodically(
                    stop_event=asyncio.Event(),
                ),
                timeout=2,
            )

            cleanup.assert_not_called()

    asyncio.run(scenario())