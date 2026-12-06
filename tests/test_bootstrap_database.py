
import pytest

from alembic.config import Config
from alembic.script import ScriptDirectory

from scripts.bootstrap_database import (
    validate_database_url,
    validate_empty_database,
)

def get_expected_alembic_head():
    config = Config("alembic.ini")
    script = ScriptDirectory.from_config(config)

    return script.get_current_head()

def test_bootstrap_rejects_missing_url():
    with pytest.raises(ValueError, match="explícita"):
        validate_database_url("")


def test_bootstrap_rejects_sqlite_memory():
    with pytest.raises(ValueError, match="archivo"):
        validate_database_url("sqlite:///:memory:")


def test_bootstrap_accepts_new_sqlite_database(tmp_path):
    database_path = tmp_path / "new_aura.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    validate_database_url(database_url)
    validate_empty_database(database_url)

    assert not database_path.exists()


def test_bootstrap_rejects_existing_sqlite_database(tmp_path):
    database_path = tmp_path / "existing_aura.db"
    database_path.touch()

    database_url = f"sqlite:///{database_path.as_posix()}"

    with pytest.raises(ValueError, match="ya existe"):
        validate_empty_database(database_url)


def test_bootstrap_rejects_main_database():
    with pytest.raises(ValueError, match="bases locales"):
        validate_empty_database("sqlite:///./aura.db")


def test_bootstrap_rejects_test_database():
    with pytest.raises(ValueError, match="bases locales"):
        validate_empty_database("sqlite:///./aura_test.db")


def test_bootstrap_rejects_unsupported_database():
    with pytest.raises(ValueError, match="SQLite y PostgreSQL"):
        validate_database_url("mysql://localhost/aura")


def test_bootstrap_rejects_wrong_postgres_driver():
    with pytest.raises(ValueError, match="psycopg"):
        validate_database_url(
            "postgresql://localhost/aura"
        )


def test_registry_creates_complete_sqlite_schema(tmp_path):
    """El registro debe permitir crear las 16 tablas de AURA."""

    from sqlalchemy import create_engine, inspect

    from app.config.database import Base
    from app.models import registry  # noqa: F401

    database_path = tmp_path / "aura_bootstrap_schema.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    engine = create_engine(database_url)

    try:
        Base.metadata.create_all(bind=engine)

        inspector = inspect(engine)
        actual_tables = set(inspector.get_table_names())
        expected_tables = set(Base.metadata.tables.keys())

        assert len(expected_tables) == 16
        assert actual_tables == expected_tables
        assert "auth_sessions" in actual_tables
        assert "users" in actual_tables
        assert "login_attempts" in actual_tables

    finally:
        engine.dispose()



def test_registry_creates_columns_and_foreign_keys(tmp_path):
    """El esquema SQLite debe coincidir con los modelos de AURA."""

    from sqlalchemy import create_engine, inspect

    from app.config.database import Base
    from app.models import registry  # noqa: F401

    database_path = tmp_path / "aura_schema_validation.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    engine = create_engine(database_url)

    try:
        Base.metadata.create_all(bind=engine)
        inspector = inspect(engine)

        for table_name, table in Base.metadata.tables.items():
            actual_columns = {
                column["name"]
                for column in inspector.get_columns(table_name)
            }

            expected_columns = set(table.columns.keys())

            assert actual_columns == expected_columns, (
                f"Columnas diferentes en {table_name}"
            )

            actual_foreign_keys = {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                )
                for fk in inspector.get_foreign_keys(table_name)
            }

            expected_foreign_keys = {
                (
                    tuple(column.name for column in fk.columns),
                    fk.referred_table.name,
                    tuple(element.column.name for element in fk.elements),
                )
                for fk in table.foreign_key_constraints
            }

            assert actual_foreign_keys == expected_foreign_keys, (
                f"Claves foráneas diferentes en {table_name}"
            )

    finally:
        engine.dispose()



def test_create_database_schema_creates_16_tables(tmp_path):
    """El bootstrap debe crear las 16 tablas en una SQLite nueva."""

    from sqlalchemy import create_engine, inspect

    from scripts.bootstrap_database import create_database_schema

    database_path = tmp_path / "new_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    create_database_schema(database_url)

    assert database_path.exists()

    engine = create_engine(database_url)

    try:
        tables = set(inspect(engine).get_table_names())

        assert len(tables) == 16
        assert "users" in tables
        assert "auth_sessions" in tables
        assert "login_attempts" in tables

    finally:
        engine.dispose()


def test_create_database_schema_rejects_second_execution(tmp_path):
    """El bootstrap no debe ejecutarse dos veces sobre la misma base."""

    from scripts.bootstrap_database import create_database_schema

    database_path = tmp_path / "repeated_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    create_database_schema(database_url)

    with pytest.raises(ValueError, match="ya existe"):
        create_database_schema(database_url)



def test_create_database_schema_preserves_unique_constraints(tmp_path):
    """El esquema debe conservar las restricciones de unicidad."""

    from sqlalchemy import create_engine, inspect

    from scripts.bootstrap_database import create_database_schema

    database_path = tmp_path / "unique_constraints.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    create_database_schema(database_url)

    engine = create_engine(database_url)

    try:
        inspector = inspect(engine)

        def unique_column_sets(table_name):
            constraints = inspector.get_unique_constraints(table_name)
            indexes = inspector.get_indexes(table_name)

            unique_sets = {
                frozenset(item["column_names"])
                for item in constraints
                if item.get("column_names")
            }

            unique_sets.update(
                frozenset(item["column_names"])
                for item in indexes
                if item.get("unique") and item.get("column_names")
            )

            return unique_sets

        users_unique = unique_column_sets("users")
        sessions_unique = unique_column_sets("auth_sessions")

        assert frozenset({"email"}) in users_unique
        assert frozenset({"token_hash"}) in sessions_unique

        session_indexes = {
            frozenset(index["column_names"])
            for index in inspector.get_indexes("auth_sessions")
        }

        assert frozenset({"user_id"}) in session_indexes

    finally:
        engine.dispose()



def test_stamp_database_revision_uses_explicit_connection(tmp_path):
    """Alembic debe registrar su revisión en la base indicada."""

    from sqlalchemy import create_engine, inspect, text

    from scripts.bootstrap_database import (
        create_database_schema,
        stamp_database_revision,
    )

    database_path = tmp_path / "alembic_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    create_database_schema(database_url)

    engine = create_engine(database_url)

    try:

        with engine.begin() as connection:
            stamp_database_revision(connection)



        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())

            assert len(tables) == 17
            assert "alembic_version" in tables
            assert "login_attempts" in tables

            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()

            assert revision == get_expected_alembic_head()

    finally:
        engine.dispose()



def test_bootstrap_sqlite_database_complete(tmp_path):
    """El bootstrap debe crear el esquema y registrar Alembic."""

    from sqlalchemy import create_engine, inspect, text

    from scripts.bootstrap_database import bootstrap_sqlite_database

    database_path = tmp_path / "complete_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    bootstrap_sqlite_database(database_url)

    engine = create_engine(database_url)

    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())

            assert len(tables) == 17
            assert "users" in tables
            assert "auth_sessions" in tables
            assert "login_attempts" in tables
            assert "alembic_version" in tables

            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()

            assert revision == get_expected_alembic_head()

    finally:
        engine.dispose()



def test_bootstrap_removes_new_sqlite_on_stamp_failure(
    tmp_path,
    monkeypatch,
):
    """Un fallo de Alembic no debe dejar una SQLite incompleta."""

    import pytest

    import scripts.bootstrap_database as bootstrap

    database_path = tmp_path / "failed_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    def simulate_stamp_failure(connection):
        raise RuntimeError("Fallo simulado de Alembic")

    monkeypatch.setattr(
        bootstrap,
        "stamp_database_revision",
        simulate_stamp_failure,
    )

    with pytest.raises(
        RuntimeError,
        match="Fallo simulado de Alembic",
    ):
        bootstrap.bootstrap_sqlite_database(database_url)

    assert not database_path.exists(), (
        "El bootstrap dejó una base SQLite incompleta."
    )


def test_bootstrap_preserves_file_created_during_validation(
    tmp_path,
    monkeypatch,
):
    """No modificar un archivo creado por otro proceso."""

    import pytest
    import scripts.bootstrap_database as bootstrap

    database_path = tmp_path / "concurrent_bootstrap.db"
    database_url = f"sqlite:///{database_path.as_posix()}"

    original_validate = bootstrap.validate_empty_database
    validation_count = 0

    def simulate_concurrent_creation(url):
        nonlocal validation_count

        original_validate(url)
        validation_count += 1

        if validation_count == 1:
            database_path.write_bytes(b"ARCHIVO_AJENO")

    monkeypatch.setattr(
        bootstrap,
        "validate_empty_database",
        simulate_concurrent_creation,
    )

    with pytest.raises(Exception):
        bootstrap.bootstrap_sqlite_database(database_url)

    assert database_path.read_bytes() == b"ARCHIVO_AJENO"


def test_production_requires_explicit_database_url():
    """Producción no debe utilizar SQLite por defecto."""
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env.pop("AURA_DATABASE_URL", None)
    env["ENVIRONMENT"] = "production"

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.config.database",
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "AURA_DATABASE_URL" in result.stderr



def test_production_rejects_sqlite_database(tmp_path):
    """Producción debe rechazar SQLite incluso con URL explícita."""

    import os
    import subprocess
    import sys

    database_path = tmp_path / "production.db"

    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env["AURA_DATABASE_URL"] = (
        f"sqlite:///{database_path.as_posix()}"
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app.config.database",
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "PostgreSQL" in result.stderr
    assert not database_path.exists()



def test_production_accepts_postgresql_psycopg():
    """Producción acepta PostgreSQL con psycopg."""

    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env["ENVIRONMENT"] = "production"
    env["AURA_DATABASE_URL"] = (
        "postgresql+psycopg://test_user:test_password"
        "@localhost:5432/aura_test"
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from app.config.database import DATABASE_URL; "
                "from sqlalchemy.engine import make_url; "
                "assert make_url(DATABASE_URL).drivername "
                "== 'postgresql+psycopg'"
            ),
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
