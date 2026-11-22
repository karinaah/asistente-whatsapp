
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker


ENVIRONMENT = os.getenv(
    "ENVIRONMENT",
    "development",
).lower()

configured_database_url = os.getenv("AURA_DATABASE_URL")

if ENVIRONMENT == "production":
    if not configured_database_url:
        raise RuntimeError(
            "AURA_DATABASE_URL es obligatoria en producción."
        )

    database_url = make_url(configured_database_url)

    if database_url.drivername != "postgresql+psycopg":
        raise RuntimeError(
            "En producción, AURA_DATABASE_URL debe utilizar "
            "PostgreSQL con el driver psycopg."
        )

DATABASE_URL = configured_database_url or "sqlite:///./aura.db"

connect_args = {}

if DATABASE_URL.startswith("sqlite"):
    connect_args = {
        "check_same_thread": False,
    }

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


class Base(DeclarativeBase):
    pass
