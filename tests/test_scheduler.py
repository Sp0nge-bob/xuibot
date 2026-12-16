"""Тесты планировщика, неблокирующей очистки памяти и защиты жизненного цикла подписок."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot import scheduler as sched_mod


def test_scheduler_job_defaults():
    defaults = sched_mod.scheduler._job_defaults
    assert defaults["misfire_grace_time"] >= 300
    assert defaults["coalesce"] is True
    assert defaults["max_instances"] == 1


@pytest.mark.asyncio
async def test_start_scheduler_staggers_jobs_and_orders_expiry_before_purge(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sched_mod.settings, "EXPIRED_PURGE_ENABLED", True)
    monkeypatch.setattr(sched_mod.settings, "EXPIRY_REMINDER_ENABLED", True)

    try:
        sched_mod.start_scheduler()
        jobs = {job.id: job for job in sched_mod.scheduler.get_jobs()}

        expected_ids = {
            "heartbeat",
            "check_nodes_health",
            "full_nodes_sync",
            "check_expired",
            "purge_stale_expired",
            "expire_stale_pending",
            "expiry_reminder",
        }
        assert expected_ids.issubset(jobs.keys())

        run_times = [jobs[jid].next_run_time for jid in expected_ids]
        assert all(rt is not None for rt in run_times)
        # Все стартовые времена разнесены и не сталкиваются на одной секунде
        rounded = {rt.replace(microsecond=0) for rt in run_times}
        assert len(rounded) == len(expected_ids)

        assert jobs["check_expired"].next_run_time < jobs["purge_stale_expired"].next_run_time
        assert jobs["heartbeat"].next_run_time.second != jobs["check_nodes_health"].next_run_time.second
    finally:
        sched_mod.stop_scheduler()
        sched_mod.scheduler.remove_all_jobs()


@pytest.mark.asyncio
async def test_heartbeat_runs_stats_before_async_trim(monkeypatch: pytest.MonkeyPatch):
    order: list[str] = []

    async def fake_stats() -> dict[str, int]:
        order.append("get_admin_stats")
        return {"users": 10, "paid_subs": 5, "trial_subs": 1, "paid_orders": 20}

    async def fake_trim_async() -> None:
        order.append("trim_memory_async")

    monkeypatch.setattr(sched_mod.db, "get_admin_stats", fake_stats)
    monkeypatch.setattr("utils.memory.trim_memory_async", fake_trim_async)

    await sched_mod.heartbeat_job()

    assert order == ["get_admin_stats", "trim_memory_async"]


@pytest.mark.asyncio
async def test_expiry_and_purge_serialized_by_lock(monkeypatch: pytest.MonkeyPatch):
    active_inside = 0
    max_concurrent = 0
    events: list[str] = []

    async def fake_get_expired():
        nonlocal active_inside, max_concurrent
        active_inside += 1
        max_concurrent = max(max_concurrent, active_inside)
        events.append("check_start")
        await asyncio.sleep(0.03)
        events.append("check_end")
        active_inside -= 1
        return []

    async def fake_purge():
        nonlocal active_inside, max_concurrent
        active_inside += 1
        max_concurrent = max(max_concurrent, active_inside)
        events.append("purge_start")
        await asyncio.sleep(0.03)
        events.append("purge_end")
        active_inside -= 1
        return {"enabled": True, "panel_deleted": 0, "panel_nodes_failed": 0, "subs": 0, "deleted": 0, "failed": 0}

    monkeypatch.setattr(sched_mod.db, "get_expired_subscriptions", fake_get_expired)
    monkeypatch.setattr(sched_mod, "purge_stale_expired_subscriptions", fake_purge)

    await asyncio.gather(
        sched_mod.check_expired_subscriptions(),
        sched_mod.purge_stale_expired_subscriptions_job(),
    )

    assert max_concurrent == 1
    assert events in (
        ["check_start", "check_end", "purge_start", "purge_end"],
        ["purge_start", "purge_end", "check_start", "check_end"],
    )


@pytest.mark.asyncio
async def test_ensure_subscription_on_primary_skips_expired_missing_client():
    from services import node_sync

    expired_sub = {
        "id": 777,
        "tg_id": 123456,
        "client_email": "tg123456",
        "sub_id": "sub_expired_test",
        "end_date": (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(),
        "traffic_limit_gb": 0,
        "is_active": 1,
    }

    mock_api = MagicMock()
    deactivate_mock = AsyncMock()
    provision_mock = AsyncMock()
    purge_sec_mock = AsyncMock()

    with patch.object(node_sync, "get_api", AsyncMock(return_value=mock_api)), \
         patch.object(node_sync.nodes_db, "get_primary_node", AsyncMock(return_value={"id": 1})), \
         patch.object(node_sync, "ensure_bot_group_on_node", AsyncMock()), \
         patch.object(node_sync, "_unified_get_client_info", AsyncMock(return_value=None)), \
         patch.object(node_sync, "purge_client_on_secondaries", purge_sec_mock), \
         patch.object(node_sync, "provision_client", provision_mock), \
         patch.object(node_sync.db, "deactivate_subscription", deactivate_mock):
        result = await node_sync.ensure_subscription_on_primary(expired_sub)

    assert result == "skipped"
    provision_mock.assert_not_awaited()
    purge_sec_mock.assert_not_awaited()
    deactivate_mock.assert_awaited_once_with(777)
