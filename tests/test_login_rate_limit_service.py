from datetime import datetime, timedelta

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


NOW = datetime(2026, 12, 5, 19, 45)

EMAIL = "user@example.com"
IP = "192.0.2.10"


@pytest.fixture
def db():

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
    )

    with SessionLocal() as session:
        yield session

    engine.dispose()


@pytest.fixture
def service(monkeypatch):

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

    return LoginRateLimitService()


def reserve(
    service,
    db,
    email=EMAIL,
    ip=IP,
    now=NOW,
):

    return service.reserve_attempt(
        db=db,
        email=email,
        client_ip=ip,
        now=now,
    )


def test_first_attempt_allowed(db, service):

    result = reserve(service, db)

    assert result.allowed is True
    assert result.retry_after == 0


def test_five_attempts_allowed(db, service):

    for _ in range(5):

        assert reserve(
            service,
            db,
        ).allowed is True


def test_sixth_attempt_blocked(db, service):

    for _ in range(5):
        reserve(service, db)

    result = reserve(service, db)

    assert result.allowed is False
    assert result.retry_after == 900


def test_block_expires(db, service):

    for _ in range(5):
        reserve(service, db)

    result = reserve(
        service,
        db,
        now=NOW + timedelta(minutes=15),
    )

    assert result.allowed is True


def test_block_is_not_extended(db, service):

    for _ in range(5):
        reserve(service, db)

    result = reserve(
        service,
        db,
        now=NOW + timedelta(minutes=5),
    )

    assert result.allowed is False
    assert result.retry_after == 600

    result = reserve(
        service,
        db,
        now=NOW + timedelta(minutes=15),
    )

    assert result.allowed is True


def test_window_expires(db, service):

    for _ in range(4):
        reserve(service, db)

    new_time = NOW + timedelta(minutes=15)

    for _ in range(5):

        assert reserve(
            service,
            db,
            now=new_time,
        ).allowed is True

    assert reserve(
        service,
        db,
        now=new_time,
    ).allowed is False


def test_email_normalization(db, service):

    for _ in range(5):

        reserve(
            service,
            db,
            email="  USER@example.com  ",
        )

    assert reserve(
        service,
        db,
        email="user@example.com",
    ).allowed is False


def test_different_email_allowed(db, service):

    for _ in range(5):
        reserve(service, db)

    assert reserve(
        service,
        db,
        email="another@example.com",
    ).allowed is True


def test_different_ip_allowed(db, service):

    for _ in range(5):
        reserve(service, db)

    assert reserve(
        service,
        db,
        ip="192.0.2.20",
    ).allowed is True


def test_ip_limit_across_emails(db, service):

    for index in range(30):

        result = reserve(
            service,
            db,
            email=f"user{index}@example.com",
        )

        assert result.allowed is True

    result = reserve(
        service,
        db,
        email="new@example.com",
    )

    assert result.allowed is False
    assert result.retry_after == 900


def test_reset_account(db, service):

    for _ in range(5):
        reservation = reserve(service, db)

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=reservation,
        now=NOW,
    )

    assert reset is True

    assert reserve(
        service,
        db,
    ).allowed is True

def test_reset_preserves_ip_counter(db, service):

    for _ in range(5):
        reservation = reserve(service, db)

    service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=reservation,
        now=NOW,
    )

    ip_key = service.build_key(
        "ip",
        IP,
    )

    counter = db.get(
        LoginAttemptDB,
        ip_key,
    )

    assert counter.attempt_count == 5


def test_counters_persist_across_services(db, service):

    for _ in range(5):
        reserve(service, db)

    another_service = LoginRateLimitService()

    assert reserve(
        another_service,
        db,
    ).allowed is False


def test_rate_limiting_disabled(
    db,
    service,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_rate_limit_enabled",
        False,
    )

    for _ in range(40):

        assert reserve(
            service,
            db,
        ).allowed is True

    assert db.query(
        LoginAttemptDB
    ).count() == 0


def test_invalid_configuration(
    db,
    service,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_max_attempts",
        0,
    )

    with pytest.raises(
        ValueError,
        match="valores positivos",
    ):

        reserve(service, db)


def test_keys_do_not_store_raw_email_or_ip(service):

    keys = service.build_keys(
        email=EMAIL,
        client_ip=IP,
    )

    for key in keys:

        assert EMAIL not in key
        assert IP not in key
        assert len(key) <= 80


def test_ipv4_mapped_ipv6_normalization(service):

    assert service.normalize_ip(
        "::ffff:192.0.2.10"
    ) == IP


def test_invalid_ip_normalization(service):

    assert service.normalize_ip(
        "invalid-ip"
    ) == "unknown"


def test_rollback_on_repository_failure(
    db,
    service,
    monkeypatch,
):

    def fail_save(*args, **kwargs):

        raise RuntimeError(
            "Simulated database failure"
        )

    monkeypatch.setattr(
        service.repository,
        "save",
        fail_save,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated database failure",
    ):

        reserve(service, db)

    assert db.query(
        LoginAttemptDB
    ).count() == 0

def test_reset_preserves_later_attempts(db, service):

    first_reservation = reserve(service, db)

    reserve(
        service,
        db,
        now=NOW + timedelta(seconds=1),
    )

    reserve(
        service,
        db,
        now=NOW + timedelta(seconds=2),
    )

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=first_reservation,
        now=NOW + timedelta(seconds=3),
    )

    assert reset is False

    counter = db.get(
        LoginAttemptDB,
        first_reservation.account_key,
    )

    assert counter.attempt_count == 3


def test_reset_rejects_blocked_reservation(db, service):

    for _ in range(5):
        reserve(service, db)

    blocked = reserve(service, db)

    assert blocked.allowed is False

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=blocked,
        now=NOW,
    )

    assert reset is False

    assert reserve(service, db).allowed is False


def test_reset_rejects_different_email(db, service):

    reservation = reserve(service, db)

    reset = service.reset_account(
        db=db,
        email="other@example.com",
        client_ip=IP,
        reservation=reservation,
        now=NOW,
    )

    assert reset is False


def test_reset_rejects_different_ip(db, service):

    reservation = reserve(service, db)

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip="192.0.2.20",
        reservation=reservation,
        now=NOW,
    )

    assert reset is False


def test_reset_rejects_old_window(db, service):

    old_reservation = reserve(service, db)

    new_time = NOW + timedelta(minutes=16)

    new_reservation = reserve(
        service,
        db,
        now=new_time,
    )

    assert new_reservation.allowed is True

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=old_reservation,
        now=new_time,
    )

    assert reset is False


def test_reset_preserves_later_block(db, service):

    first_reservation = reserve(service, db)

    for _ in range(4):
        reserve(service, db)

    reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=first_reservation,
        now=NOW,
    )

    assert reset is False

    result = reserve(service, db)

    assert result.allowed is False
    assert result.retry_after == 900

def test_blocked_ip_does_not_create_new_counters(
    db,
    service,
):

    for index in range(30):

        reserve(
            service,
            db,
            email=f"user{index}@example.com",
        )

    initial_count = db.query(
        LoginAttemptDB
    ).count()

    assert initial_count == 31

    for index in range(100):

        result = reserve(
            service,
            db,
            email=f"blocked{index}@example.com",
        )

        assert result.allowed is False

    final_count = db.query(
        LoginAttemptDB
    ).count()

    assert final_count == initial_count


def test_reservation_cannot_be_reset_twice(
    db,
    service,
):

    reservation = reserve(service, db)

    first_reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=reservation,
        now=NOW + timedelta(seconds=1),
    )

    assert first_reset is True

    second_reset = service.reset_account(
        db=db,
        email=EMAIL,
        client_ip=IP,
        reservation=reservation,
        now=NOW + timedelta(seconds=2),
    )

    assert second_reset is False


def test_each_reservation_has_unique_identifier(db, service):
    first = reserve(service, db)
    second = reserve(service, db)
    assert first.reservation_id is not None
    assert second.reservation_id is not None
    assert len(first.reservation_id) == 32
    assert first.reservation_id != second.reservation_id


def test_old_reservation_rejected_with_same_timestamp(db, service):
    first = reserve(service, db, now=NOW)
    assert service.reset_account(db=db, email=EMAIL, client_ip=IP,
                                 reservation=first, now=NOW) is True
    second = reserve(service, db, now=NOW)
    assert service.reset_account(db=db, email=EMAIL, client_ip=IP,
                                 reservation=first, now=NOW) is False
    counter = db.get(LoginAttemptDB, second.account_key)
    assert counter.attempt_count == 1
    assert counter.reservation_id == second.reservation_id


def test_successful_reset_invalidates_identifier(db, service):
    reservation = reserve(service, db)
    assert service.reset_account(db=db, email=EMAIL, client_ip=IP,
                                 reservation=reservation, now=NOW) is True
    counter = db.get(LoginAttemptDB, reservation.account_key)
    assert counter.reservation_id is None
    assert counter.attempt_count == 0


def test_expired_reservation_cannot_reset(db, service):
    reservation = reserve(service, db)
    assert service.reset_account(db=db, email=EMAIL, client_ip=IP,
                                 reservation=reservation,
                                 now=NOW + timedelta(minutes=16)) is False


def test_latest_reservation_can_reset(db, service):
    reserve(service, db)
    latest = reserve(service, db)
    assert service.reset_account(db=db, email=EMAIL, client_ip=IP,
                                 reservation=latest, now=NOW) is True
    counter = db.get(LoginAttemptDB, latest.account_key)
    assert counter.attempt_count == 0
    assert counter.reservation_id is None
