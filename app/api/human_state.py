
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config.dependencies import get_db
from app.config.auth_dependencies import get_current_user
from app.models.human_state import HumanState
from app.models.user_db import UserDB
from app.services.human_state_service import HumanStateService


router = APIRouter(
    prefix="/human-state",
    tags=["Human State"],
)

service = HumanStateService()


@router.post(
    "",
    response_model=HumanState,
)
def save_human_state(
    human_state: HumanState,
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> HumanState:

    service.save(
        db=db,
        human_state=human_state,
        user_id=current_user.id,
    )

    return human_state


@router.get(
    "/latest",
    response_model=HumanState | None,
)
def get_latest_human_state(
    db: Session = Depends(get_db),
    current_user: UserDB = Depends(get_current_user),
) -> HumanState | None:

    return service.get_latest(
        db=db,
        user_id=current_user.id,
    )
