"""scope conversation context sessions by user

Revision ID: e15eb592b2df
Revises: 27b43429b6c0
Create Date: 2026-12-02 22:41:42.364305

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers, used by Alembic.
revision: str = "e15eb592b2df"
down_revision: Union[str, Sequence[str], None] = "27b43429b6c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE_NAME = "conversation_context"

NAMING_CONVENTION = {
    "uq": "uq_%(table_name)s_%(column_0_name)s",
}

USER_SESSION_CONSTRAINT = (
    "uq_conversation_context_user_session"
)

LEGACY_SESSION_INDEX = (
    "uq_conversation_context_legacy_session"
)


def upgrade() -> None:
    """Upgrade schema."""

    connection = op.get_bind()
    inspector = sa.inspect(connection)

    unique_constraints = inspector.get_unique_constraints(
        TABLE_NAME
    )

    global_constraint = next(
        (
            constraint
            for constraint in unique_constraints
            if constraint["column_names"] == ["session_id"]
        ),
        None,
    )

    if global_constraint is None:
        raise RuntimeError(
            "No se encontro la restriccion unica original "
            "de conversation_context.session_id."
        )

    constraint_name = (
        global_constraint["name"]
        or "uq_conversation_context_session_id"
    )

    with op.batch_alter_table(
        TABLE_NAME,
        naming_convention=NAMING_CONVENTION,
    ) as batch_op:

        batch_op.drop_constraint(
            constraint_name,
            type_="unique",
        )

        batch_op.create_unique_constraint(
            USER_SESSION_CONSTRAINT,
            ["user_id", "session_id"],
        )

    op.create_index(
        LEGACY_SESSION_INDEX,
        TABLE_NAME,
        ["session_id"],
        unique=True,
        sqlite_where=sa.text("user_id IS NULL"),
        postgresql_where=sa.text("user_id IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""

    connection = op.get_bind()

    duplicate = connection.execute(
        sa.text(
            """
            SELECT session_id
            FROM conversation_context
            GROUP BY session_id
            HAVING COUNT(*) > 1
            LIMIT 1
            """
        )
    ).first()

    if duplicate is not None:
        raise RuntimeError(
            "No se puede restaurar la unicidad global "
            "de session_id porque existen sesiones "
            "compartidas entre distintos propietarios."
        )

    op.drop_index(
        LEGACY_SESSION_INDEX,
        table_name=TABLE_NAME,
    )

    with op.batch_alter_table(
        TABLE_NAME,
        naming_convention=NAMING_CONVENTION,
    ) as batch_op:

        batch_op.drop_constraint(
            USER_SESSION_CONSTRAINT,
            type_="unique",
        )

        batch_op.create_unique_constraint(
            "uq_conversation_context_session_id",
            ["session_id"],
        )