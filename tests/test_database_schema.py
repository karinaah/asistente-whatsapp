from sqlalchemy import MetaData
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from app.config.database import Base

# Importar los modelos para registrar sus tablas
from app.models import (
    adaptive_profile_db,
    auth_session_db,
    conversation_context_db,
    conversation_message_db,
    daily_plan_db,
    human_state_db,
    login_attempt_db,
    notification_db,
    proactive_follow_up_db,
    recommendation_history_db,
    recurring_availability_db,
    routine_db,
    task_db,
    task_execution_db,
    user_db,
    user_profile_db,
)


EXPECTED_TABLES = {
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


def test_all_database_models_registered():
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_database_foreign_keys_resolve():
    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            assert foreign_key.column is not None


def test_database_tables_have_primary_keys():
    for table in Base.metadata.tables.values():
        assert len(table.primary_key.columns) > 0


def test_all_tables_compile_for_postgresql():
    """
    Verifica que los modelos de AURA puedan generar
    instrucciones CREATE TABLE para PostgreSQL.
    """
    tables = Base.metadata.sorted_tables

    assert len(tables) == len(EXPECTED_TABLES)

    for table in tables:
        compiled_sql = str(
            CreateTable(table).compile(
                dialect=postgresql.dialect()
            )
        )

        assert "CREATE TABLE" in compiled_sql.upper()