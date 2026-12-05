from app.models.schedule import (
    PlanningResponse,
    ScheduledTask,
)
from app.models.task import Task
from app.services.daily_plan_service import DailyPlanService
from datetime import date, datetime, time
from unittest.mock import patch

import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config.database import Base
from app.models.registry import *
from app.models.schedule import PlanningFromDBRequest
from app.models.recommendation import DecisionContext
from app.services.recommendation_workflow_service import (
    RecommendationWorkflowService,
)
from tests.factories.task_factory import make_task
from app.models.user_db import UserDB
from app.models.recurring_availability import (
    RecurringAvailability,
)
from app.services.recurring_availability_service import (
    RecurringAvailabilityService,
)
from app.services.task_service import TaskService

@pytest.fixture
def real_users(workflow_db):

    user_1 = UserDB(name="Usuario 1")
    user_2 = UserDB(name="Usuario 2")

    workflow_db.add_all([user_1, user_2])
    workflow_db.commit()

    return user_1.id, user_2.id


def create_real_task(
    db,
    user_id,
    title="Estudiar ingles",
    estimated_minutes=30,
    priority="media",
):

    return TaskService().create(
        db=db,
        task=make_task(
            user_id=user_id,
            title=title,
            estimated_minutes=estimated_minutes,
            priority=priority,
            preferred_date=FIXED_NOW.date(),
        ),
    )


def create_availability(
    db,
    user_id,
    start_time,
    end_time,
):

    return RecurringAvailabilityService().create(
        db=db,
        availability=RecurringAvailability(
            user_id=user_id,
            weekday=FIXED_NOW.weekday(),
            start_time=start_time,
            end_time=end_time,
        ),
    )


def test_recommendation_with_real_availability(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, _ = real_users

    create_real_task(workflow_db, user_1)

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.user_id == user_1

    assert (
        recommendation.scheduled_task.start_time
        == FIXED_NOW
    )


def test_recommendation_respects_availability_gap(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, _ = real_users

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 19, 30
    )

    create_real_task(workflow_db, user_1)

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(19, 0),
    )

    create_availability(
        workflow_db,
        user_1,
        time(20, 0),
        time(22, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 20, 0)
    )


def test_recommendation_respects_start_minutes(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, _ = real_users

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 18, 0
    )

    create_real_task(workflow_db, user_1)

    create_availability(
        workflow_db,
        user_1,
        time(18, 30),
        time(22, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 18, 30)
    )


def test_recommendation_respects_end_minutes(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, _ = real_users

    create_real_task(
        workflow_db,
        user_1,
        estimated_minutes=30,
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(21, 30),
    )

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 21, 0
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.end_time
        == datetime(2026, 12, 3, 21, 30)
    )


def test_recommendation_isolates_real_user_tasks(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, user_2 = real_users

    create_real_task(
        workflow_db,
        user_1,
        title="Tarea propia",
        priority="media",
    )

    create_real_task(
        workflow_db,
        user_2,
        title="Tarea privada de otro usuario",
        priority="alta",
    )

    for user_id in [user_1, user_2]:

        create_availability(
            workflow_db,
            user_id,
            time(18, 0),
            time(22, 0),
        )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.title == "Tarea propia"
    assert recommendation.task.user_id == user_1

    own_history = (
        service.recommendation_history_service.get_all(
            db=workflow_db,
            user_id=user_1,
        )
    )

    other_history = (
        service.recommendation_history_service.get_all(
            db=workflow_db,
            user_id=user_2,
        )
    )

    assert len(own_history) == 1
    assert own_history[0].task_title == "Tarea propia"
    assert other_history == []


def test_recommendation_excludes_other_user_tasks(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):

    user_1, user_2 = real_users

    create_real_task(
        workflow_db,
        user_2,
        title="Tarea de otro usuario",
        priority="alta",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

FIXED_NOW = datetime(2026, 12, 3, 20, 30)


@pytest.fixture
def workflow_db():

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(bind=engine)

    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()
        engine.dispose()


@pytest.fixture
def service():
    return RecommendationWorkflowService()


@pytest.fixture
def fixed_clock():

    with patch(
        "app.services.recommendation_workflow_service.datetime"
    ) as mock_datetime:

        mock_datetime.now.return_value = FIXED_NOW

        yield mock_datetime


def test_recommendation_uses_current_time_for_today(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    task = make_task(
        title="Estudiar ingles",
        estimated_minutes=30,
        priority="alta",
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
        break_minutes=15,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is not None
    assert recommendation.task.title == "Estudiar ingles"

    assert (
        recommendation.scheduled_task.start_time
        == FIXED_NOW
    )

    assert (
        recommendation.scheduled_task.end_time
        == datetime(2026, 12, 3, 21, 0)
    )


def test_recommendation_after_available_hours_returns_none(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    task = make_task(
        title="Estudiar ingles",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=8,
        day_end_hour=18,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is None


def test_recommendation_without_tasks_returns_none(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is None


def test_recommendation_preserves_explicit_start_time(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    task = make_task(
        title="Revisar proyecto AURA",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
        planning_start_time=time(21, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 21, 0)
    )


def test_recommendation_preserves_future_plan_start(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    task = make_task(
        title="Preparar informe",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=date(2026, 12, 4),
        day_start_hour=9,
        day_end_hour=18,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 4, 9, 0)
    )

def test_recommendation_before_available_hours(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 16, 0
    )

    task = make_task(
        title="Estudiar ingles",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 18, 0)
    )


def test_recommendation_when_task_does_not_fit(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 21, 45
    )

    task = make_task(
        title="Estudiar ingles",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is None


def test_recommendation_does_not_mutate_request(
    workflow_db,
    service,
    fixed_clock,
    monkeypatch,
):

    task = make_task(
        title="Revisar proyecto AURA",
        estimated_minutes=30,
    )

    monkeypatch.setattr(
        service.planning_workflow_service.task_service,
        "get_plannable",
        lambda *args, **kwargs: [task],
    )

    request = PlanningFromDBRequest(
        plan_date=FIXED_NOW.date(),
        day_start_hour=18,
        day_end_hour=22,
    )

    original_request = request.model_dump()

    recommendation = service.recommend(
        db=workflow_db,
        request=request,
    )

    assert recommendation is not None

    assert request.model_dump() == original_request

    assert request.planning_start_time is None

def test_recommendation_with_overlapping_availability(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    create_real_task(workflow_db, user_1)

    for start, end in [
        (time(18, 0), time(21, 0)),
        (time(19, 0), time(19, 30)),
        (time(21, 0), time(22, 0)),
    ]:
        create_availability(
            workflow_db,
            user_1,
            start,
            end,
        )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert (
        recommendation.scheduled_task.start_time
        == FIXED_NOW
    )

def test_recommendation_cannot_exceed_exact_end(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 21, 15
    )

    create_real_task(
        workflow_db,
        user_1,
        estimated_minutes=30,
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(21, 30),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

def test_recommendation_with_short_availability(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 18, 0
    )

    create_real_task(
        workflow_db,
        user_1,
        estimated_minutes=20,
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 15),
        time(18, 45),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 18, 15)
    )

    assert (
        recommendation.scheduled_task.end_time
        == datetime(2026, 12, 3, 18, 35)
    )

def test_recommendation_near_midnight(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    fixed_clock.now.return_value = datetime(
        2026, 12, 3, 23, 0
    )

    create_real_task(
        workflow_db,
        user_1,
        estimated_minutes=30,
    )

    create_availability(
        workflow_db,
        user_1,
        time(22, 0),
        time(23, 30),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.end_time
        == datetime(2026, 12, 3, 23, 30)
    )

def test_recommendation_isolates_user_availability(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, user_2 = real_users

    create_real_task(workflow_db, user_1)

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(19, 0),
    )

    create_availability(
        workflow_db,
        user_2,
        time(20, 0),
        time(22, 0),
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

def save_confirmed_plan(db, user_id, entries):

    plan = PlanningResponse(
        scheduled_tasks=[
            ScheduledTask(
                task=Task.model_validate(task),
                start_time=datetime.combine(
                    FIXED_NOW.date(),
                    start,
                ),
                end_time=datetime.combine(
                    FIXED_NOW.date(),
                    end,
                ),
            )
            for task, start, end in entries
        ],
        unscheduled_tasks=[],
        timeline=[],
    )

    DailyPlanService().save(
        db=db,
        user_id=user_id,
        plan_date=FIXED_NOW.date(),
        plan=plan,
    )

    return plan

def test_recommendation_uses_confirmed_plan(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    task = create_real_task(
        workflow_db,
        user_1,
        title="Tarea confirmada",
        estimated_minutes=60,
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (task, time(20, 0), time(21, 0)),
        ],
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.id == task.id

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 20, 0)
    )

    assert (
        recommendation.scheduled_task.end_time
        == datetime(2026, 12, 3, 21, 0)
    )

def test_recommendation_skips_completed_plan_tasks(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    completed_task = create_real_task(
        workflow_db,
        user_1,
        title="Tarea completada",
    )

    pending_task = create_real_task(
        workflow_db,
        user_1,
        title="Siguiente tarea",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (
                completed_task,
                time(20, 15),
                time(20, 45),
            ),
            (
                pending_task,
                time(21, 0),
                time(21, 30),
            ),
        ],
    )

    TaskService().mark_completed(
        db=workflow_db,
        task_id=completed_task.id,
        user_id=user_1,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.id == pending_task.id

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 21, 0)
    )

def test_recommendation_skips_deleted_plan_tasks(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    task = create_real_task(
        workflow_db,
        user_1,
        title="Tarea eliminada",
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (task, time(20, 30), time(21, 0)),
        ],
    )

    TaskService().delete(
        db=workflow_db,
        task_id=task.id,
        user_id=user_1,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

def test_recommendation_does_not_replan_expired_agenda(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    task = create_real_task(
        workflow_db,
        user_1,
        title="Tarea atrasada",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (task, time(18, 0), time(18, 30)),
        ],
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

def test_recommendation_preserves_confirmed_plan_and_proposal(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    task = create_real_task(
        workflow_db,
        user_1,
        title="Tarea confirmada",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    confirmed = save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (task, time(21, 0), time(21, 30)),
        ],
    )

    proposal = PlanningResponse(
        scheduled_tasks=[
            ScheduledTask(
                task=Task.model_validate(task),
                start_time=FIXED_NOW,
                end_time=datetime(
                    2026, 12, 3, 21, 0
                ),
            )
        ],
        unscheduled_tasks=[],
        timeline=[],
    )

    daily_plan_service = DailyPlanService()

    daily_plan_service.save_proposal(
        db=workflow_db,
        user_id=user_1,
        plan_date=FIXED_NOW.date(),
        proposal=proposal,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert (
        recommendation.scheduled_task.start_time
        == datetime(2026, 12, 3, 21, 0)
    )

    saved_plan = daily_plan_service.get(
        db=workflow_db,
        user_id=user_1,
        plan_date=FIXED_NOW.date(),
    )

    saved_proposal = daily_plan_service.get_proposal(
        db=workflow_db,
        user_id=user_1,
        plan_date=FIXED_NOW.date(),
    )

    assert saved_plan == confirmed
    assert saved_proposal == proposal

def test_recommendation_ignores_other_user_plan(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, user_2 = real_users

    own_task = create_real_task(
        workflow_db,
        user_1,
        title="Mi tarea",
    )

    other_task = create_real_task(
        workflow_db,
        user_2,
        title="Tarea privada",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    save_confirmed_plan(
        workflow_db,
        user_2,
        [
            (
                other_task,
                time(20, 30),
                time(21, 0),
            ),
        ],
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.id == own_task.id
    assert recommendation.task.user_id == user_1

def test_recommendation_respects_confirmed_plan_context(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    personal_task = TaskService().create(
        db=workflow_db,
        task=make_task(
            user_id=user_1,
            title="Tarea personal",
            context="personal",
            estimated_minutes=30,
            preferred_date=FIXED_NOW.date(),
        ),
    )

    work_task = TaskService().create(
        db=workflow_db,
        task=make_task(
            user_id=user_1,
            title="Tarea de trabajo",
            context="trabajo",
            estimated_minutes=30,
            preferred_date=FIXED_NOW.date(),
        ),
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [
            (
                personal_task,
                time(20, 30),
                time(21, 0),
            ),
            (
                work_task,
                time(21, 15),
                time(21, 45),
            ),
        ],
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
            context="trabajo",
        ),
        user_id=user_1,
    )

    assert recommendation is not None
    assert recommendation.task.id == work_task.id

def test_recommendation_respects_empty_confirmed_plan(
    workflow_db,
    service,
    fixed_clock,
    real_users,
    monkeypatch,
):
    user_1, _ = real_users

    create_real_task(
        workflow_db,
        user_1,
        title="Tarea sin programar",
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    save_confirmed_plan(
        workflow_db,
        user_1,
        [],
    )

    def unexpected_replanning(*args, **kwargs):
        pytest.fail(
            "No se debe generar una nueva planificación"
        )

    monkeypatch.setattr(
        service.planning_workflow_service,
        "create_plan_from_db",
        unexpected_replanning,
    )

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is None

def test_recommendation_does_not_persist_temporary_plan(
    workflow_db,
    service,
    fixed_clock,
    real_users,
):
    user_1, _ = real_users

    create_real_task(
        workflow_db,
        user_1,
    )

    create_availability(
        workflow_db,
        user_1,
        time(18, 0),
        time(22, 0),
    )

    daily_plan_service = DailyPlanService()

    assert daily_plan_service.get(
        db=workflow_db,
        user_id=user_1,
        plan_date=FIXED_NOW.date(),
    ) is None

    recommendation = service.recommend(
        db=workflow_db,
        request=PlanningFromDBRequest(
            plan_date=FIXED_NOW.date(),
        ),
        user_id=user_1,
    )

    assert recommendation is not None

    assert daily_plan_service.get(
        db=workflow_db,
        user_id=user_1,
        plan_date=FIXED_NOW.date(),
    ) is None                                                