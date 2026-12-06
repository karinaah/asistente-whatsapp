import asyncio
import importlib

from unittest.mock import patch

import pytest

from app.config.settings import settings


main_module = importlib.import_module("app.main")


@pytest.fixture
def maintenance_settings(monkeypatch):

    monkeypatch.setattr(
        settings,
        "environment",
        "production",
    )

    monkeypatch.setattr(
        settings,
        "login_rate_limit_enabled",
        True,
    )

    monkeypatch.setattr(
        settings,
        "login_cleanup_enabled",
        True,
    )


def test_maintenance_starts_and_stops_in_production(
    maintenance_settings,
):

    async def scenario():

        started = asyncio.Event()
        stopped = asyncio.Event()

        async def fake_run(stop_event):

            started.set()

            await stop_event.wait()

            stopped.set()

        with patch.object(
            main_module.LoginMaintenanceService,
            "run_periodically",
            side_effect=fake_run,
        ) as run:

            await main_module.on_startup()

            try:

                await asyncio.wait_for(
                    started.wait(),
                    timeout=2,
                )

                task = (
                    main_module.app.state
                    .login_maintenance_task
                )

                assert task is not None
                assert not task.done()

                run.assert_called_once()

            finally:

                await asyncio.wait_for(
                    main_module.on_shutdown(),
                    timeout=2,
                )

            assert stopped.is_set()

            assert task.done()

            assert (
                main_module.app.state
                .login_maintenance_task
                is None
            )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "environment,rate_limit_enabled,cleanup_enabled",
    [
        ("development", True, True),
        ("production", False, True),
        ("production", True, False),
    ],
)
def test_maintenance_does_not_start_when_disabled(
    maintenance_settings,
    monkeypatch,
    environment,
    rate_limit_enabled,
    cleanup_enabled,
):

    monkeypatch.setattr(
        settings,
        "environment",
        environment,
    )

    monkeypatch.setattr(
        settings,
        "login_rate_limit_enabled",
        rate_limit_enabled,
    )

    monkeypatch.setattr(
        settings,
        "login_cleanup_enabled",
        cleanup_enabled,
    )

    async def scenario():

        with patch.object(
            main_module.LoginMaintenanceService,
            "run_periodically",
        ) as run:

            await main_module.on_startup()

            try:

                assert (
                    main_module.app.state
                    .login_maintenance_task
                    is None
                )

                run.assert_not_called()

            finally:

                await main_module.on_shutdown()

    asyncio.run(scenario())


def test_shutdown_without_maintenance(
    maintenance_settings,
    monkeypatch,
):

    monkeypatch.setattr(
        settings,
        "login_cleanup_enabled",
        False,
    )

    async def scenario():

        await main_module.on_startup()

        await main_module.on_shutdown()

        # Una segunda llamada tampoco debe fallar.
        await main_module.on_shutdown()

        assert (
            main_module.app.state
            .login_maintenance_task
            is None
        )

    asyncio.run(scenario())