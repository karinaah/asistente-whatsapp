
from sqlalchemy.orm import Session

from app.models.human_state import HumanState
from app.models.human_state_db import HumanStateDB


class HumanStateRepository:

    def save(
        self,
        db: Session,
        human_state: HumanState,
        user_id: int | None = None,
    ) -> HumanStateDB:

        state_db = HumanStateDB(
            user_id=user_id,
            energy=(
                human_state.energy.value
                if human_state.energy
                else None
            ),
            focus=(
                human_state.focus.value
                if human_state.focus
                else None
            ),
            stress=(
                human_state.stress.value
                if human_state.stress
                else None
            ),
            available_minutes=human_state.available_minutes,
        )

        db.add(state_db)
        db.commit()
        db.refresh(state_db)

        return state_db

    def get_latest(
        self,
        db: Session,
        user_id: int | None = None,
    ) -> HumanStateDB | None:

        return (
            db.query(HumanStateDB)
            .filter(HumanStateDB.user_id == user_id)
            .order_by(
                HumanStateDB.created_at.desc(),
                HumanStateDB.id.desc(),
            )
            .first()
        )
