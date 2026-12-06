from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from math import ceil
from ipaddress import ip_address
from uuid import uuid4

from sqlalchemy.orm import Session

from app.config.settings import settings
from app.models.login_attempt_db import LoginAttemptDB
from app.repositories.login_attempt_repository import (
    LoginAttemptRepository,
)


@dataclass(frozen=True)
class LoginRateLimitResult:

    allowed: bool
    retry_after: int = 0

    account_key: str | None = None
    reservation_id: str | None = None


class LoginRateLimitService:

    def __init__(self):

        self.repository = LoginAttemptRepository()

    @staticmethod
    def normalize_ip(client_ip: str) -> str:

        try:
            address = ip_address(client_ip.strip())

            mapped = getattr(
                address,
                "ipv4_mapped",
                None,
            )

            return str(mapped or address)

        except ValueError:
            return "unknown"

    @staticmethod
    def build_key(
        scope: str,
        value: str,
    ) -> str:

        digest = sha256(
            value.encode("utf-8")
        ).hexdigest()

        return f"{scope}:{digest}"

    def build_keys(
        self,
        email: str,
        client_ip: str,
    ) -> dict[str, int]:

        normalized_email = email.strip().lower()
        normalized_ip = self.normalize_ip(client_ip)

        account_key = self.build_key(
            "account",
            f"{normalized_email}|{normalized_ip}",
        )

        ip_key = self.build_key(
            "ip",
            normalized_ip,
        )

        return {
            account_key: settings.login_max_attempts,
            ip_key: settings.login_ip_max_attempts,
        }

    @staticmethod
    def validate_settings() -> None:

        values = [
            settings.login_max_attempts,
            settings.login_ip_max_attempts,
            settings.login_window_minutes,
            settings.login_block_minutes,
        ]

        if any(value <= 0 for value in values):
            raise ValueError(
                "La configuración de rate limiting "
                "debe contener valores positivos."
            )

    def refresh_counter(
        self,
        counter: LoginAttemptDB,
        now: datetime,
    ) -> None:

        if counter.blocked_until is not None:

            if counter.blocked_until > now:
                return

            counter.attempt_count = 0
            counter.blocked_until = None
            counter.window_started_at = now
            counter.updated_at = now
            counter.reservation_id = None

            return

        window_end = (
            counter.window_started_at
            + timedelta(
                minutes=settings.login_window_minutes
            )
        )

        if now >= window_end:

            counter.attempt_count = 0
            counter.window_started_at = now
            counter.updated_at = now
            counter.reservation_id = None

    def reserve_attempt(
        self,
        db: Session,
        email: str,
        client_ip: str,
        now: datetime | None = None,
    ) -> LoginRateLimitResult:

        if not settings.login_rate_limit_enabled:
            return LoginRateLimitResult(allowed=True)

        self.validate_settings()

        keys = self.build_keys(
            email=email,
            client_ip=client_ip,
        )

        counters = {}

        try:

            # Adquirir bloqueos en orden consistente.
            initial_time = now or datetime.utcnow()

            ip_key = next(
                key
                for key in keys
                if key.startswith("ip:")
            )

            account_key = next(
                key
                for key in keys
                if key.startswith("account:")
            )

            # Adquirir siempre primero el bloqueo de IP.
            ip_counter = (
                self.repository.get_or_create_locked(
                    db=db,
                    key=ip_key,
                    now=initial_time,
                )
            )

            current_time = now or datetime.utcnow()

            self.refresh_counter(
                counter=ip_counter,
                now=current_time,
            )

            if (
                ip_counter.blocked_until is not None
                and ip_counter.blocked_until > current_time
            ):

                retry_after = ceil(
                    (
                        ip_counter.blocked_until
                        - current_time
                    ).total_seconds()
                )

                db.commit()

                return LoginRateLimitResult(
                    allowed=False,
                    retry_after=retry_after,
                )

            counters[ip_key] = ip_counter

            counters[account_key] = (
                self.repository.get_or_create_locked(
                    db=db,
                    key=account_key,
                    now=current_time,
                )
            )
            # Obtener la hora después de adquirir
            # los bloqueos de escritura.
            current_time = now or datetime.utcnow()

            retry_after = 0

            for counter in counters.values():

                self.refresh_counter(
                    counter=counter,
                    now=current_time,
                )

                if (
                    counter.blocked_until is not None
                    and counter.blocked_until > current_time
                ):

                    remaining = ceil(
                        (
                            counter.blocked_until
                            - current_time
                        ).total_seconds()
                    )

                    retry_after = max(
                        retry_after,
                        remaining,
                    )

            if retry_after > 0:

                db.commit()

                return LoginRateLimitResult(
                    allowed=False,
                    retry_after=retry_after,
                )

            reservation_id = uuid4().hex

            for key, counter in counters.items():

                counter.attempt_count += 1
                counter.updated_at = current_time

                if key == account_key:
                    counter.reservation_id = reservation_id

                if counter.attempt_count >= keys[key]:

                    counter.blocked_until = (
                        current_time
                        + timedelta(
                            minutes=settings.login_block_minutes
                        )
                    )

                self.repository.save(
                    db=db,
                    counter=counter,
                )

            result = LoginRateLimitResult(
                allowed=True,
                account_key=account_key,
                reservation_id=reservation_id,
            )

            db.commit()

            return result

        except Exception:

            db.rollback()
            raise

    def reset_account(
        self,
        db: Session,
        email: str,
        client_ip: str,
        reservation: LoginRateLimitResult,
        now: datetime | None = None,
    ) -> bool:

        if not settings.login_rate_limit_enabled:
            return False

        if not reservation.allowed or not reservation.reservation_id:
            return False

        normalized_email = email.strip().lower()
        normalized_ip = self.normalize_ip(client_ip)

        account_key = self.build_key(
            "account",
            f"{normalized_email}|{normalized_ip}",
        )

        if reservation.account_key != account_key:
            return False

        try:

            counter = (
                self.repository.get_or_create_locked(
                    db=db,
                    key=account_key,
                    now=now or datetime.utcnow(),
                )
            )

            current_time = now or datetime.utcnow()
            self.refresh_counter(counter=counter, now=current_time)

            if counter.reservation_id != reservation.reservation_id:
                db.rollback()
                return False

            counter.attempt_count = 0
            counter.blocked_until = None
            counter.window_started_at = current_time
            counter.updated_at = current_time
            counter.reservation_id = None

            self.repository.save(
                db=db,
                counter=counter,
            )

            db.commit()

            return True

        except Exception:

            db.rollback()
            raise

    def cleanup_expired(
        self,
        db: Session,
        now: datetime | None = None,
    ) -> int:

        self.validate_settings()

        if settings.login_retention_hours <= 0:
            raise ValueError(
                "La retención debe ser positiva."
            )

        current_time = now or datetime.utcnow()

        retention_minutes = max(
            settings.login_retention_hours * 60,
            settings.login_window_minutes,
            settings.login_block_minutes,
        )

        cutoff = current_time - timedelta(
            minutes=retention_minutes,
        )

        try:

            deleted_count = self.repository.delete_expired(
                db=db,
                cutoff=cutoff,
                now=current_time,
            )

            db.commit()

            return deleted_count

        except Exception:

            db.rollback()
            raise
