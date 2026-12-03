
"""add user ownership to human states and recommendation history

Revision ID: 27b43429b6c0
Revises: 691dbc404f52
Create Date: 2026-11-30 16:44:42.696588

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "27b43429b6c0"
down_revision: Union[str, Sequence[str], None] = "691dbc404f52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add user ownership to human states and recommendation history."""

    with op.batch_alter_table("human_states") as batch_op:

        batch_op.add_column(
            sa.Column(
                "user_id",
                sa.Integer(),
                nullable=True,
            )
        )

        batch_op.create_foreign_key(
            "fk_human_states_user_id",
            "users",
            ["user_id"],
            ["id"],
        )

        batch_op.create_index(
            "ix_human_states_user_id",
            ["user_id"],
            unique=False,
        )

    with op.batch_alter_table("recommendation_history") as batch_op:

        batch_op.add_column(
            sa.Column(
                "user_id",
                sa.Integer(),
                nullable=True,
            )
        )

        batch_op.create_foreign_key(
            "fk_recommendation_history_user_id",
            "users",
            ["user_id"],
            ["id"],
        )

        batch_op.create_index(
            "ix_recommendation_history_user_id",
            ["user_id"],
            unique=False,
        )


def downgrade() -> None:
    """Remove user ownership from both tables."""

    with op.batch_alter_table("recommendation_history") as batch_op:

        batch_op.drop_index(
            "ix_recommendation_history_user_id",
        )

        batch_op.drop_constraint(
            "fk_recommendation_history_user_id",
            type_="foreignkey",
        )

        batch_op.drop_column("user_id")

    with op.batch_alter_table("human_states") as batch_op:

        batch_op.drop_index(
            "ix_human_states_user_id",
        )

        batch_op.drop_constraint(
            "fk_human_states_user_id",
            type_="foreignkey",
        )

        batch_op.drop_column("user_id")
