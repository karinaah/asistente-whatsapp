import asyncio
import logging

from app.config.database import SessionLocal
from app.config.settings import settings
from app.services.login_rate_limit_service import (
    LoginRateLimitService,
)


logger = logging.getLogger(__name__)


class LoginMaintenanceService:

    def cleanup_once(self) -> int:

        with SessionLocal() as db:

            deleted_count = (
                LoginRateLimitService().cleanup_expired(
                    db=db,
                )
            )

        logger.info(
            "Mantenimiento de autenticación: "
            "%s contadores eliminados",
            deleted_count,
        )

        return deleted_count

    async def run_periodically(
        self,
        stop_event: asyncio.Event,
    ) -> None:

        interval_minutes = (
            settings.login_cleanup_interval_minutes
        )

        if interval_minutes <= 0:

            logger.error(
                "Intervalo de mantenimiento inválido."
            )

            return

        interval_seconds = interval_minutes * 60

        while not stop_event.is_set():

            try:

                await asyncio.to_thread(
                    self.cleanup_once
                )

            except Exception:

                logger.exception(
                    "Error durante el mantenimiento "
                    "de autenticación."
                )

            try:

                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=interval_seconds,
                )

            except asyncio.TimeoutError:

                continue