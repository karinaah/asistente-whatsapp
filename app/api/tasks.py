from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config.dependencies import get_db
from app.config.auth_dependencies import get_current_user
from app.models.user_db import UserDB
from app.models.task import Task, TaskRequest, TaskResponse, TaskUpdate
from app.config.service_dependencies import (
    get_ai_service,
    get_task_service,
)
from app.services.task_service import TaskService
from app.services.ai_service import AIService


router = APIRouter(
    prefix="/tasks",
    tags=["Tasks"],
    dependencies=[Depends(get_current_user)],
)



@router.post("/extract", response_model=TaskResponse)
def extract_tasks(
    request: TaskRequest,
    ai_service: AIService = Depends(get_ai_service),
) -> TaskResponse:
    tasks = ai_service.extract_tasks(request.text)

    return TaskResponse(tasks=tasks)



@router.get("/", response_model=list[Task])
def get_tasks(
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    return task_service.get_for_user(
        db=db,
        user_id=current_user.id,
    )




@router.patch("/{task_id}/complete", response_model=Task)
def complete_task(
    task_id: int,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    task = task_service.get_by_id(
        db=db,
        task_id=task_id,
    )

    if task is None or task.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    completed_task = task_service.mark_completed(
        db=db,
        task_id=task_id,
        user_id=current_user.id,
    )

    if completed_task is None:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    return completed_task



@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    task = task_service.get_by_id(
        db=db,
        task_id=task_id,
    )

    if task is None or task.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    deleted = task_service.delete(
        db=db,
        task_id=task_id,
        user_id=current_user.id,
    )

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    return {
        "message": "Tarea eliminada correctamente",
        "task_id": task_id,
    }




@router.get("/{task_id}", response_model=Task)
def get_task_by_id(
    task_id: int,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    task = task_service.get_by_id(
        db=db,
        task_id=task_id,
    )

    if task is None or task.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    return task



@router.patch("/{task_id}", response_model=Task)
def update_task(
    task_id: int,
    request: TaskUpdate,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    task = task_service.get_by_id(
        db=db,
        task_id=task_id,
    )

    if task is None or task.user_id != current_user.id:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    updated_task = task_service.update(
        db=db,
        task_id=task_id,
        request=request,
        user_id=current_user.id,
    )

    if updated_task is None:
        raise HTTPException(
            status_code=404,
            detail="Tarea no encontrada",
        )

    return updated_task



@router.post("/", response_model=Task, status_code=201)
def create_task(
    task: Task,
    db: Session = Depends(get_db),
    task_service: TaskService = Depends(get_task_service),
    current_user: UserDB = Depends(get_current_user),
):
    task_for_user = task.model_copy(
        update={"user_id": current_user.id}
    )

    return task_service.create(
        db=db,
        task=task_for_user,
    )
