from datetime import datetime

from sqlalchemy.orm import Session

from app.models.recommendation import (
    DecisionContext,
    Recommendation,
)

from app.models.schedule import (
    PlanningFromDBRequest,
    PlanningResponse,
)

from app.services.adaptive_profile_service import (
    AdaptiveProfileService,
)

from app.services.daily_plan_service import (
    DailyPlanService,
)

from app.services.decision_engine import DecisionEngine

from app.services.human_state_service import (
    HumanStateService,
)

from app.services.planning_workflow_service import (
    PlanningWorkflowService,
)

from app.services.recommendation_history_service import (
    RecommendationHistoryService,
)

from app.services.task_service import TaskService


class RecommendationWorkflowService:

    def __init__(self) -> None:

        self.planning_workflow_service = (
            PlanningWorkflowService()
        )

        self.human_state_service = (
            HumanStateService()
        )

        self.adaptive_profile_service = (
            AdaptiveProfileService()
        )

        self.recommendation_history_service = (
            RecommendationHistoryService()
        )

        self.daily_plan_service = DailyPlanService()

        self.task_service = TaskService()

        self.decision_engine = DecisionEngine()

    def _get_confirmed_plan(
        self,
        db: Session,
        request: PlanningFromDBRequest,
        user_id: int,
    ) -> PlanningResponse | None:

        confirmed_plan = self.daily_plan_service.get(
            db=db,
            user_id=user_id,
            plan_date=request.plan_date,
        )

        if confirmed_plan is None:
            return None

        current_tasks = self.task_service.get_plannable(
            db=db,
            user_id=user_id,
        )

        current_tasks_by_id = {
            task.id: task
            for task in current_tasks
            if task.id is not None
            and task.user_id == user_id
        }

        valid_scheduled_tasks = []

        for scheduled in confirmed_plan.scheduled_tasks:

            current_task = current_tasks_by_id.get(
                scheduled.task.id
            )

            if current_task is None:
                continue

            if (
                current_task.preferred_date is not None
                and current_task.preferred_date
                != request.plan_date
            ):
                continue

            if (
                request.context is not None
                and current_task.context != request.context
            ):
                continue

            updated_scheduled_task = scheduled.model_copy(
                update={
                    "task": current_task,
                }
            )

            valid_scheduled_tasks.append(
                updated_scheduled_task
            )

        return confirmed_plan.model_copy(
            update={
                "scheduled_tasks": valid_scheduled_tasks,
            }
        )

    def _create_temporary_plan(
        self,
        db: Session,
        request: PlanningFromDBRequest,
        now: datetime,
        user_id: int | None = None,
    ) -> PlanningResponse:

        planning_request = request

        if (
            request.plan_date == now.date()
            and request.planning_start_time is None
        ):

            current_start_time = now.time().replace(
                second=0,
                microsecond=0,
            )

            planning_request = request.model_copy(
                update={
                    "planning_start_time": current_start_time,
                }
            )

        return (
            self.planning_workflow_service
            .create_plan_from_db(
                db=db,
                request=planning_request,
                user_id=user_id,
            )
        )

    def recommend(
        self,
        db: Session,
        request: PlanningFromDBRequest,
        user_id: int | None = None,
    ) -> Recommendation | None:

        now = datetime.now()

        plan = None

        if user_id is not None:

            plan = self._get_confirmed_plan(
                db=db,
                request=request,
                user_id=user_id,
            )

        if plan is None:

            plan = self._create_temporary_plan(
                db=db,
                request=request,
                now=now,
                user_id=user_id,
            )

        human_state = (
            request.human_state
            or self.human_state_service.get_latest(
                db=db,
                user_id=user_id,
            )
        )

        adaptive_profile = (
            self.adaptive_profile_service.get(
                db=db,
                user_id=user_id,
            )
        )

        decision_context = DecisionContext(
            current_time=now,
            plan=plan,
            context=request.context,
            available_minutes=request.available_minutes,
            human_state=human_state,
            adaptive_profile=adaptive_profile,
        )

        recommendation = (
            self.decision_engine.recommend(
                decision_context
            )
        )

        if recommendation is not None:

            self.recommendation_history_service.save(
                db=db,
                recommendation=recommendation,
                human_state=human_state,
                user_id=user_id,
            )

        return recommendation