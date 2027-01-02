"""Уведомления админам при смене доступности нод 3x-ui."""
from __future__ import annotations

import html
from typing import Any, Optional

from loguru import logger

from config.settings import settings
from db import xui_nodes as nodes_db

NODE_DOWN_ALERT_THRESHOLD = 3

_last_known_healthy: dict[int, bool] = {}
_consecutive_failures: dict[int, int] = {}
_down_alert_sent: dict[int, bool] = {}


def reset_alert_state(node_id: int | None = None) -> None:
    if node_id is None:
        _last_known_healthy.clear()
        _consecutive_failures.clear()
        _down_alert_sent.clear()
        return
    _last_known_healthy.pop(node_id, None)
    _consecutive_failures.pop(node_id, None)
    _down_alert_sent.pop(node_id, None)


def _short_host(host: str, max_len: int = 48) -> str:
    host = (host or "").strip()
    if len(host) <= max_len:
        return host
    return host[: max_len - 1] + "…"


def _down_text(
    *,
    node: dict[str, Any],
    error: Optional[str],
    is_primary: bool,
    failures: int | None = None,
) -> str:
    name = html.escape(str(node.get("name") or f"#{node.get('id')}"))
    host = html.escape(_short_host(str(node.get("host") or "")))
    err = html.escape((error or "неизвестная ошибка")[:300])
    failures_line = (
        f"Неудачных проверок подряд: <b>{failures}</b>\n"
        if failures is not None and failures > 1
        else ""
    )
    if is_primary:
        return (
            "🔴 <b>★ Primary недоступна</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"Нода: <b>{name}</b>\n"
            f"Host: <code>{host}</code>\n"
            f"Ошибка: <code>{err}</code>\n"
            f"{failures_line}\n"
            "<i>Бот для пользователей заблокирован до восстановления панели.</i>"
        )
    return (
        "🔴 <b>Нода недоступна</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Нода: <b>{name}</b>\n"
        f"Host: <code>{host}</code>\n"
        f"Ошибка: <code>{err}</code>\n"
        f"{failures_line}\n"
        "<i>Синхронизация с этой панелью может не работать. Основной бот продолжает работу.</i>"
    )


def _recovery_text(*, node: dict[str, Any], is_primary: bool) -> str:
    name = html.escape(str(node.get("name") or f"#{node.get('id')}"))
    host = html.escape(_short_host(str(node.get("host") or "")))
    if is_primary:
        return (
            "🟢 <b>★ Primary снова доступна</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"Нода: <b>{name}</b>\n"
            f"Host: <code>{host}</code>\n\n"
            "<i>Бот для пользователей разблокирован.</i>"
        )
    return (
        "🟢 <b>Нода снова доступна</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Нода: <b>{name}</b>\n"
        f"Host: <code>{host}</code>"
    )


def node_down_alert_kb(node_id: int) -> Any:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🔄 Проверить и восстановить доступ",
            callback_data=f"adm:node:retry_alert:{node_id}",
        )],
        [InlineKeyboardButton(
            text="⚙️ Управление нодой",
            callback_data=f"adm:node:{node_id}",
        )],
    ])


def node_up_alert_kb(node_id: int) -> Any:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="⚙️ Управление нодой",
            callback_data=f"adm:node:{node_id}",
        )],
    ])


def set_node_last_healthy(node_id: int, healthy: bool) -> None:
    _last_known_healthy[node_id] = healthy
    if healthy:
        _consecutive_failures[node_id] = 0
        _down_alert_sent[node_id] = False


async def _notify_admins(text: str, reply_markup: Any = None) -> int:
    admin_ids = list(settings.BOT_ADMINS)
    if not admin_ids:
        logger.warning("Node alert skipped — BOT_ADMINS empty")
        return 0

    from bot.sender import send_message

    sent = 0
    for admin_id in admin_ids:
        try:
            await send_message(admin_id, text, reply_markup=reply_markup)
            sent += 1
        except Exception as e:
            logger.error("Node alert failed for admin {}: {}", admin_id, e)
    return sent


async def process_health_transitions(results: list[dict[str, Any]]) -> dict[str, int]:
    """
    Отправляет админам уведомления только при смене состояния ноды.
    Первый вызов после старта процесса лишь запоминает baseline без алертов.
    Down-алерт отправляется только после NODE_DOWN_ALERT_THRESHOLD неудачных проверок подряд;
    recovery-алерт — только если down-алерт ранее был отправлен.
    """
    if not results:
        return {"down": 0, "up": 0, "seeded": 0}

    primary = await nodes_db.get_primary_node()
    primary_id = int(primary["id"]) if primary and primary.get("id") else None

    down_alerts = 0
    up_alerts = 0
    seeded = 0

    for result in results:
        node_id = int(result.get("node_id") or 0)
        if not node_id:
            continue

        node = await nodes_db.get_node(node_id)
        if not node or not node.get("is_enabled"):
            reset_alert_state(node_id)
            continue

        now_ok = bool(result.get("ok"))
        prev_ok = _last_known_healthy.get(node_id)
        is_primary = primary_id is not None and node_id == primary_id

        if prev_ok is None:
            _last_known_healthy[node_id] = now_ok
            _consecutive_failures[node_id] = 0 if now_ok else 1
            _down_alert_sent[node_id] = False
            seeded += 1
            continue

        if now_ok:
            _consecutive_failures[node_id] = 0
            _last_known_healthy[node_id] = True
            if _down_alert_sent.get(node_id):
                sent = await _notify_admins(
                    _recovery_text(node=node, is_primary=is_primary),
                    reply_markup=node_up_alert_kb(node_id),
                )
                _down_alert_sent[node_id] = False
                if sent:
                    up_alerts += 1
                    logger.info(
                        "Node alert: [{}] восстановлена, уведомлено админов: {}",
                        node.get("name"),
                        sent,
                    )
            continue

        fails = _consecutive_failures.get(node_id, 0) + 1
        _consecutive_failures[node_id] = fails
        if fails < NODE_DOWN_ALERT_THRESHOLD:
            logger.info(
                "Node alert deferred: [{}] неудача {}/{} подряд",
                node.get("name"),
                fails,
                NODE_DOWN_ALERT_THRESHOLD,
            )
            continue

        if _down_alert_sent.get(node_id):
            continue

        _last_known_healthy[node_id] = False
        sent = await _notify_admins(
            _down_text(
                node=node,
                error=result.get("error"),
                is_primary=is_primary,
                failures=fails,
            ),
            reply_markup=node_down_alert_kb(node_id),
        )
        if sent:
            _down_alert_sent[node_id] = True
            down_alerts += 1
            logger.warning(
                "Node alert: [{}] недоступна ({} неудач подряд), уведомлено админов: {}",
                node.get("name"),
                fails,
                sent,
            )

    return {"down": down_alerts, "up": up_alerts, "seeded": seeded}