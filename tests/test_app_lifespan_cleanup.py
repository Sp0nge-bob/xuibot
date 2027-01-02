"""Тесты гарантированного закрытия БД и воркеров в app.lifespan."""
from unittest.mock import AsyncMock

import pytest

import app as app_mod
from config.settings import settings


@pytest.mark.asyncio
async def test_lifespan_closes_db_when_primary_startup_fails(monkeypatch):
    close_conn = AsyncMock()
    drain_q = AsyncMock()
    stop_workers = AsyncMock()
    start_workers = AsyncMock()
    shutdown_logs = []

    monkeypatch.setattr("services.crypto.validate_encryption_config", lambda: None)
    monkeypatch.setattr(app_mod, "bind_event_loop", lambda loop: None)
    monkeypatch.setattr(app_mod, "init_db", AsyncMock())
    monkeypatch.setattr(
        app_mod,
        "ensure_primary_ready_at_startup",
        AsyncMock(side_effect=RuntimeError("primary down")),
    )
    monkeypatch.setattr(app_mod, "start_fulfillment_workers", start_workers)
    monkeypatch.setattr(app_mod, "drain_fulfillment_queue", drain_q)
    monkeypatch.setattr(app_mod, "stop_fulfillment_workers", stop_workers)
    monkeypatch.setattr(app_mod, "close_connection", close_conn)
    monkeypatch.setattr(
        "config.logging_setup.shutdown_session_logging",
        lambda reason="": shutdown_logs.append(reason),
    )

    with pytest.raises(RuntimeError, match="primary down"):
        async with app_mod.lifespan(app_mod.app):
            pass

    close_conn.assert_awaited_once()
    start_workers.assert_not_awaited()
    drain_q.assert_not_awaited()
    stop_workers.assert_not_awaited()
    assert shutdown_logs == ["webhook_startup_failed"]


@pytest.mark.asyncio
async def test_lifespan_normal_shutdown_runs_all_cleanups(monkeypatch):
    close_conn = AsyncMock()
    drain_q = AsyncMock()
    stop_workers = AsyncMock()
    start_workers = AsyncMock()
    shutdown_logs = []

    monkeypatch.setattr(settings, "START_BOT_IN_WEBAPP", False)
    monkeypatch.setattr("services.crypto.validate_encryption_config", lambda: None)
    monkeypatch.setattr(app_mod, "bind_event_loop", lambda loop: None)
    monkeypatch.setattr(app_mod, "init_db", AsyncMock())
    monkeypatch.setattr(app_mod, "ensure_primary_ready_at_startup", AsyncMock())
    monkeypatch.setattr(app_mod, "start_fulfillment_workers", start_workers)
    monkeypatch.setattr(app_mod, "drain_fulfillment_queue", drain_q)
    monkeypatch.setattr(app_mod, "stop_fulfillment_workers", stop_workers)
    monkeypatch.setattr(app_mod, "close_connection", close_conn)
    monkeypatch.setattr(
        "config.logging_setup.shutdown_session_logging",
        lambda reason="": shutdown_logs.append(reason),
    )

    async with app_mod.lifespan(app_mod.app):
        pass

    start_workers.assert_awaited_once()
    drain_q.assert_awaited_once()
    stop_workers.assert_awaited_once()
    close_conn.assert_awaited_once()
    assert shutdown_logs == ["webhook_shutdown"]
