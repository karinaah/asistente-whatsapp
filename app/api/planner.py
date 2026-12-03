from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.models.task import TaskStatus
from app.config.dependencies import get_db
from app.config.service_dependencies import get_task_service
from app.models.schedule import (
    PlanningFromDBRequest,
    PlanningRequest,
    PlanningResponse,
)
from app.services.planner_service import PlannerService
from app.services.task_service import TaskService
from app.config.service_dependencies import (
    get_adaptive_planning_service,
    get_task_service,
)
from app.services.adaptive_planning_service import (
    AdaptivePlanningService,
)

from app.config.auth_dependencies import get_current_user
from app.models.user_db import UserDB

router = APIRouter(
    prefix="/planner",
    tags=["Planner"],
    dependencies=[Depends(get_current_user)],
)

planner_service = PlannerService()


@router.post("/create", response_model=PlanningResponse)
def create_plan(request: PlanningRequest) -> PlanningResponse:
    return planner_service.create_plan(request)



@router.post("/create-from-db", response_model=PlanningResponse)
def create_plan_from_db(
    request: PlanningFromDBRequest,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
) -> PlanningResponse:

    tasks = task_service.get_for_user(
        db=db,
        user_id=current_user.id,
    )

    tasks = [
        task
        for task in tasks
        if task.status in {
            TaskStatus.pending,
            TaskStatus.in_progress,
        }
    ]

    planning_request = PlanningRequest(
        tasks=tasks,
        plan_date=request.plan_date,
        day_start_hour=request.day_start_hour,
        day_end_hour=request.day_end_hour,
        break_minutes=request.break_minutes,
        busy_blocks=request.busy_blocks,
        context=request.context,
    )

    return planner_service.create_plan(planning_request)



@router.post(
    "/create-adaptive",
    response_model=PlanningResponse,
)
def create_adaptive_plan(
    request: PlanningFromDBRequest,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    adaptive_planning_service: AdaptivePlanningService = Depends(
        get_adaptive_planning_service
    ),
    current_user: UserDB = Depends(get_current_user),
) -> PlanningResponse:

    tasks = task_service.get_for_user(
        db=db,
        user_id=current_user.id,
    )

    tasks = [
        task
        for task in tasks
        if task.status in {
            TaskStatus.pending,
            TaskStatus.in_progress,
        }
    ]

    planning_request = PlanningRequest(
        tasks=tasks,
        plan_date=request.plan_date,
        day_start_hour=request.day_start_hour,
        day_end_hour=request.day_end_hour,
        break_minutes=request.break_minutes,
        busy_blocks=request.busy_blocks,
        context=request.context,
    )

    return adaptive_planning_service.create_plan(
        db=db,
        request=planning_request,
        user_id=current_user.id,
    )
