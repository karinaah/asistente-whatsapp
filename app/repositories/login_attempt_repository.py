from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.login_attempt_db import LoginAttemptDB


class LoginAttemptRepository:
    """Persistencia de contadores de autenticación."""

    def get(
        self,
        db: Session,
        key: str,
    ) -> LoginAttemptDB | None:

        return db.get(
            LoginAttemptDB,
            key,
            populate_existing=True,
        )

    def get_or_create_locked(
        self,
        db: Session,
        key: str,
        now: datetime,
    ) -> LoginAttemptDB:

        dialect = db.get_bind().dialect.name

        if dialect == "postgresql":
            insert_function = postgres_insert

        elif dialect == "sqlite":
            insert_function = sqlite_insert

        else:
            raise RuntimeError(
                f"Motor de base de datos no soportado: {dialect}"
            )

        statement = insert_function(
            LoginAttemptDB
        ).values(
            key=key,
            attempt_count=0,
            window_started_at=now,
            blocked_until=None,
            updated_at=now,
        )

        statement = statement.on_conflict_do_update(
            index_elements=[LoginAttemptDB.key],
            set_={
                "key": statement.excluded.key,
            },
        )

        db.execute(statement)

        counter = self.get(
            db=db,
            key=key,
        )

        if counter is None:
            raise RuntimeError(
                "No fue posible obtener el contador."
            )

        return counter

    def save(
        self,
        db: Session,
        counter: LoginAttemptDB,
    ) -> LoginAttemptDB:

        db.add(counter)
        db.flush()

        return counter

    def delete_expired(
        self,
        db: Session,
        cutoff: datetime,
        now: datetime,
    ) -> int:

        statement = delete(
            LoginAttemptDB
        ).where(
            LoginAttemptDB.updated_at < cutoff,
            (
                LoginAttemptDB.blocked_until.is_(None)
                | (LoginAttemptDB.blocked_until <= now)
            ),
        )

        result = db.execute(statement)

        return result.rowcount