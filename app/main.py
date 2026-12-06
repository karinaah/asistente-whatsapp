import logging
from app.api.auth import router as auth_router
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.api.assistant import router as assistant_router
from app.api.planner import router as planner_router
from app.api.tasks import router as tasks_router
from app.config.logging_config import configure_logging
from app.config.settings import settings
from app.models.task_db import TaskDB
from app.models.daily_plan_db import DailyPlanDB
from app.handlers.exception_handlers import register_exception_handlers
from app.api.decision import router as decision_router
from app.models.human_state_db import HumanStateDB
from app.api.human_state import (
    router as human_state_router,
)
from app.models.recommendation_history_db import RecommendationHistoryDB
from app.api.recommendation_history import (
    router as recommendation_history_router,
)
from app.models.task_execution_db import TaskExecutionDB
from app.api.task_execution import (
    router as task_execution_router,
)
from app.models.adaptive_profile_db import AdaptiveProfileDB
from app.api.adaptive_profile import (
    router as adaptive_profile_router,
)
from app.api import explanation_api
from app.api.assistant_chat import (
    router as assistant_chat_router,
)
from app.config.csrf import csrf_protection
from app.web.routes import router as web_router
import asyncio

from app.services.login_maintenance_service import (
    LoginMaintenanceService,
)
configure_logging()


logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)
register_exception_handlers(app)
app.middleware("http")(csrf_protection)
app.mount(
    "/static",
    StaticFiles(directory="app/static"),
    name="static",
)

@app.on_event("startup")
async def on_startup() -> None:

    logger.info(
        "Iniciando %s versión %s",
        settings.app_name,
        settings.app_version,
    )

    app.state.login_maintenance_task = None

    if (
        settings.is_production
        and settings.login_rate_limit_enabled
        and settings.login_cleanup_enabled
    ):

        stop_event = asyncio.Event()

        app.state.login_maintenance_stop_event = (
            stop_event
        )

        maintenance_service = (
            LoginMaintenanceService()
        )

        app.state.login_maintenance_task = (
            asyncio.create_task(
                maintenance_service.run_periodically(
                    stop_event=stop_event,
                )
            )
        )


@app.on_event("shutdown")
async def on_shutdown() -> None:

    task = getattr(
        app.state,
        "login_maintenance_task",
        None,
    )

    if task is not None:

        app.state.login_maintenance_stop_event.set()

        await task

        app.state.login_maintenance_task = None


@app.get("/")
def home() -> dict[str, str]:
    return {
        "status": "ok",
        "application": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
    }


# Experimental APIs available only outside production.
if settings.experimental_api_enabled:
    app.include_router(tasks_router)
    app.include_router(planner_router)
    app.include_router(assistant_router)
    app.include_router(decision_router)
    app.include_router(human_state_router)
    app.include_router(recommendation_history_router)
    app.include_router(task_execution_router)
    app.include_router(adaptive_profile_router)
    app.include_router(explanation_api.router)
    app.include_router(assistant_chat_router)

# Web and authentication routes.
app.include_router(web_router)
app.include_router(auth_router)