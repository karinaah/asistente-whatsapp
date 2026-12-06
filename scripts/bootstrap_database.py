
import argparse
import sys

from sqlalchemy.engine import make_url
from pathlib import Path

from sqlalchemy import create_engine, inspect
from app.config.database import Base
from app.models import registry  # noqa: F401
from alembic import command
from alembic.config import Config

def validate_database_url(database_url: str) -> None:
    """Validar que el destino sea explícito y seguro."""

    if not database_url or not database_url.strip():
        raise ValueError(
            "Debes proporcionar una URL de base de datos explícita."
        )

    url = make_url(database_url)

    if url.get_backend_name() not in {"sqlite", "postgresql"}:
        raise ValueError(
            "Solo se admiten SQLite y PostgreSQL."
        )

    if url.get_backend_name() == "sqlite":
        if url.database in {None, "", ":memory:"}:
            raise ValueError(
                "El bootstrap requiere una base SQLite en archivo."
            )

    if url.get_backend_name() == "postgresql":
        if url.drivername != "postgresql+psycopg":
            raise ValueError(
                "PostgreSQL debe utilizar el driver psycopg."
            )


def validate_empty_database(database_url: str) -> None:
    """Rechazar bases existentes y destinos SQLite protegidos."""

    url = make_url(database_url)

    if url.get_backend_name() == "sqlite":
        database_path = Path(url.database).resolve()

        protected_paths = {
            Path("aura.db").resolve(),
            Path("aura_test.db").resolve(),
        }

        if database_path in protected_paths:
            raise ValueError(
                "No se permite ejecutar bootstrap sobre "
                "las bases locales de AURA."
            )

        if database_path.exists():
            raise ValueError(
                "El bootstrap requiere un archivo SQLite nuevo. "
                "El destino ya existe."
            )

        # No conectamos todavía a un archivo SQLite inexistente.
        return

    # PostgreSQL: comprobar que no existan tablas.
    engine = create_engine(database_url)

    try:
        with engine.connect() as connection:
            tables = inspect(connection).get_table_names()

            if tables:
                raise ValueError(
                    "La base PostgreSQL ya contiene tablas. "
                    "Bootstrap cancelado."
                )
    finally:
        engine.dispose()


def create_database_schema(database_url: str) -> None:
    """Crear el esquema de AURA en una base SQLite nueva."""

    validate_database_url(database_url)

    url = make_url(database_url)

    if url.get_backend_name() != "sqlite":
        raise ValueError(
            "La creación del esquema solo está habilitada "
            "para SQLite durante esta etapa."
        )

    validate_empty_database(database_url)

    expected_tables = set(Base.metadata.tables.keys())

    if len(expected_tables) != 16:
        raise RuntimeError(
            "El registro de modelos de AURA está incompleto."
        )

    engine = create_engine(database_url)

    try:
        Base.metadata.create_all(bind=engine)

        actual_tables = set(inspect(engine).get_table_names())

        if actual_tables != expected_tables:
            raise RuntimeError(
                "El esquema creado no coincide con los "
                "modelos registrados de AURA."
            )
    finally:
        engine.dispose()


def stamp_database_revision(connection) -> None:
    """Registrar la revisión actual de Alembic en una conexión explícita."""

    config = Config("alembic.ini")

    config.attributes["connection"] = connection

    command.stamp(config, "head")




def bootstrap_sqlite_database(database_url: str) -> None:
    """Inicializar una SQLite nueva con reserva exclusiva."""

    validate_database_url(database_url)

    url = make_url(database_url)

    if url.get_backend_name() != "sqlite":
        raise ValueError(
            "Este bootstrap solo permite SQLite por ahora."
        )

    validate_empty_database(database_url)

    database_path = Path(url.database).resolve()

    # Reservar el archivo exclusivamente.
    # Si ya existe, no lo modificamos.
    with database_path.open("xb"):
        pass

    try:
        expected_tables = set(Base.metadata.tables.keys())

        if len(expected_tables) != 16:
            raise RuntimeError(
                "El registro de modelos de AURA está incompleto."
            )

        engine = create_engine(database_url)

        try:
            Base.metadata.create_all(bind=engine)

            with engine.begin() as connection:
                stamp_database_revision(connection)

            actual_tables = set(inspect(engine).get_table_names())

            expected_tables.add("alembic_version")

            if actual_tables != expected_tables:
                raise RuntimeError(
                    "El bootstrap no generó el esquema esperado."
                )

        finally:
            engine.dispose()

    except Exception:
        # Eliminar solo el archivo reservado por este proceso.
        if database_path.exists():
            database_path.unlink()

        raise




def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inicialización segura de una base nueva de AURA."
    )

    parser.add_argument(
        "--database-url",
        required=True,
        help="URL explícita de la base de datos de destino.",
    )

    args = parser.parse_args()

    try:
        validate_database_url(args.database_url)
    except (ValueError, Exception) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        validate_database_url(args.database_url)
        validate_empty_database(args.database_url)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("URL de base de datos validada correctamente.")
    print("Todavía no se han realizado cambios en la base.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
