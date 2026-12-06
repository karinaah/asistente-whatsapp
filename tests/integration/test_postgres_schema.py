
import os

import pytest
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic.script import ScriptDirectory

@pytest.mark.postgres
def test_postgres_schema_and_alembic():
    """Valida el esquema de AURA en PostgreSQL sin modificar datos."""

    url = os.getenv("AURA_TEST_DATABASE_URL")

    if not url:
        pytest.skip("AURA_TEST_DATABASE_URL no configurada")

    if not url.startswith("postgresql+psycopg://"):
        pytest.fail("La URL de pruebas debe utilizar PostgreSQL con psycopg 3")

    engine = create_engine(
        url,
        connect_args={"sslmode": "require"},
    )

    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())

            expected_tables = {
                "adaptive_profiles",
                "auth_sessions",
                "conversation_context",
                "conversation_messages",
                "daily_plans",
                "human_states",
                "login_attempts",
                "notifications",
                "proactive_follow_ups",
                "recommendation_history",
                "recurring_availabilities",
                "routines",
                "task_executions",
                "tasks",
                "user_profiles",
                "users",
            }

            assert expected_tables.issubset(tables)
            assert "alembic_version" in tables

            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()


            config = Config("alembic.ini")
            script = ScriptDirectory.from_config(config)

            assert revision == script.get_current_head()

    finally:
        engine.dispose()



@pytest.mark.postgres
def test_postgres_user_crud():
    """Prueba CRUD de usuarios con rollback al finalizar."""

    from sqlalchemy.orm import Session
    from app.models.user_db import UserDB

    url = os.getenv("AURA_TEST_DATABASE_URL")

    if not url:
        pytest.skip("AURA_TEST_DATABASE_URL no configurada")

    if not url.startswith("postgresql+psycopg://"):
        pytest.fail("La URL debe utilizar PostgreSQL con psycopg 3")

    engine = create_engine(
        url,
        connect_args={"sslmode": "require"},
    )

    try:
        with engine.connect() as connection:
            transaction = connection.begin()

            try:
                with Session(bind=connection, expire_on_commit=False) as session:
                    # CREATE
                    user = UserDB(
                        name="Usuario Test AURA",
                        email="aura.test.crud@example.com",
                    )

                    session.add(user)
                    session.flush()

                    assert user.id is not None
                    user_id = user.id

                    # READ
                    saved_user = session.get(UserDB, user_id)

                    assert saved_user is not None
                    assert saved_user.name == "Usuario Test AURA"

                    # UPDATE
                    saved_user.name = "Usuario AURA Actualizado"
                    session.flush()
                    session.expire_all()

                    updated_user = session.get(UserDB, user_id)

                    assert updated_user.name == "Usuario AURA Actualizado"

                    # DELETE
                    session.delete(updated_user)
                    session.flush()

                    deleted_user = session.get(UserDB, user_id)

                    assert deleted_user is None

            finally:
                transaction.rollback()

    finally:
        engine.dispose()




@pytest.mark.postgres
def test_postgres_auth_session_foreign_key():
    """Valida la relacion entre usuarios y sesiones en PostgreSQL."""

    from datetime import datetime, timedelta
    from uuid import uuid4

    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = os.getenv("AURA_TEST_DATABASE_URL")

    if not url:
        pytest.skip("AURA_TEST_DATABASE_URL no configurada")

    if not url.startswith("postgresql+psycopg://"):
        pytest.fail("La URL debe utilizar PostgreSQL con psycopg 3")

    engine = create_engine(
        url,
        connect_args={"sslmode": "require"},
    )

    try:
        with engine.connect() as connection:
            transaction = connection.begin()

            try:
                # Crear usuario ficticio
                user_id = connection.execute(
                    text("""
                        INSERT INTO users (name, email, created_at, updated_at)
                        VALUES (:name, :email, :created_at, :updated_at)
                        RETURNING id
                    """),
                    {
                        "name": "Usuario FK Test",
                        "email": f"fk-{uuid4().hex}@example.com",
                        "created_at": datetime.utcnow(),
                        "updated_at": datetime.utcnow(),
                    },
                ).scalar_one()

                # Crear sesion con usuario valido
                session_id = connection.execute(
                    text("""
                        INSERT INTO auth_sessions
                            (user_id, token_hash, created_at, expires_at)
                        VALUES
                            (:user_id, :token_hash, :created_at, :expires_at)
                        RETURNING id
                    """),
                    {
                        "user_id": user_id,
                        "token_hash": uuid4().hex + uuid4().hex,
                        "created_at": datetime.utcnow(),
                        "expires_at": datetime.utcnow() + timedelta(days=7),
                    },
                ).scalar_one()

                assert session_id is not None

                # Verificar que la sesion pertenece al usuario
                linked_user_id = connection.execute(
                    text("""
                        SELECT user_id
                        FROM auth_sessions
                        WHERE id = :session_id
                    """),
                    {"session_id": session_id},
                ).scalar_one()

                assert linked_user_id == user_id

                # Usar SAVEPOINT para aislar el error esperado
                savepoint = connection.begin_nested()

                try:
                    with pytest.raises(IntegrityError):
                        connection.execute(
                            text("""
                                INSERT INTO auth_sessions
                                    (user_id, token_hash, created_at, expires_at)
                                VALUES
                                    (:user_id, :token_hash, :created_at, :expires_at)
                            """),
                            {
                                "user_id": -999999999,
                                "token_hash": uuid4().hex + uuid4().hex,
                                "created_at": datetime.utcnow(),
                                "expires_at": datetime.utcnow() + timedelta(days=7),
                            },
                        )
                finally:
                    savepoint.rollback()

                print("OK: PostgreSQL valida la relacion users/auth_sessions")

            finally:
                transaction.rollback()

    finally:
        engine.dispose()
