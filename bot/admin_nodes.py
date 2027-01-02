"""Админка: управление нодами 3x-ui."""
import html
import re

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from loguru import logger

from db import xui_nodes as nodes_db
from db import bot_settings as bot_settings_db
from config.settings import settings
from db.bot_settings import (
    SETTING_SUBSCRIPTION_INBOUNDS,
    get_setting,
    get_subscription_inbound_ids,
    get_subscription_inbounds_display,
    reset_subscription_inbounds_to_env,
    set_subscription_inbound_ids,
)
from services.node_health import check_all_nodes_health, check_node_health
from services.node_sync import (
    start_secondary_sync_workers,
    stop_secondary_sync_workers,
    sync_all_secondary_nodes,
)
from services.xui import invalidate_api_cache, normalize_xui_host
from .admin_auth import is_admin
from .admin_keyboards import admin_inbounds_kb
from .states import AdminStates
from .ui_helpers import safe_cb_answer, send_or_edit

router = Router()


def _health_icon(node: dict) -> str:
    if not node.get("is_enabled"):
        return "⚪"
    return "🟢" if node.get("is_healthy") else "🔴"


def _short_host(host: str, max_len: int = 36) -> str:
    h = normalize_xui_host(host or "")
    if len(h) > max_len:
        return h[: max_len - 3] + "..."
    return h


async def _uptime_str(node_id: int) -> str:
    pct = await nodes_db.get_uptime_24h(node_id)
    if pct is None:
        return "—"
    return f"{int(pct * 100)}%"


def _autosync_status_line(*, sync_disabled: bool) -> str:
    if sync_disabled:
        return (
            "⏸ <b>Автосинк: выключен</b>\n"
            "<i>Нет планового full sync. Выдача и продление на главной — как обычно.</i>"
        )
    return (
        "🔄 <b>Автосинк: включён</b> "
        "<i>(раз в сутки: БД↔основная + delOrphans на нодах)</i>"
    )


async def _nodes_list_bundle() -> tuple[str, list, bool]:
    nodes = await nodes_db.list_nodes()
    sync_disabled = await bot_settings_db.is_sync_disabled()
    text = await nodes_list_text(sync_disabled=sync_disabled)
    return text, nodes, sync_disabled


async def nodes_list_text(*, sync_disabled: bool | None = None) -> str:
    if sync_disabled is None:
        sync_disabled = await bot_settings_db.is_sync_disabled()
    nodes = await nodes_db.list_nodes()
    summary = await nodes_db.nodes_summary()
    lines = [
        "🖧 <b>Ноды 3x-ui</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        _autosync_status_line(sync_disabled=sync_disabled),
        "",
        f"Всего: <b>{summary['total']}</b> · healthy: <b>{summary['healthy']}</b>"
        f" / привязано: <b>{summary['enabled']}</b>",
        f"Уникальных панелей: <b>{summary.get('unique_hosts', summary['total'])}</b>",
        "",
    ]
    dupes = summary["total"] - summary.get("unique_hosts", summary["total"])
    if dupes > 0:
        lines.append(f"⚠️ Дубликатов в БД: <b>{dupes}</b> — нажмите «Очистить дубликаты»")
        lines.append("")
    lines.append(
        "<i>★ Основная — создание клиентов и инбаунды подписки.\n"
        "Вторичные — синк срока, трафика, enable и удаление.</i>"
    )
    lines.append("")
    if not nodes:
        lines.append("Нод не настроено. Сначала добавьте основную.")
    else:
        lines.append("Краткий список (подробности — по кнопке ноды):")
        for n in nodes[:15]:
            primary = " ★" if n.get("is_primary") else ""
            uptime = await _uptime_str(n["id"])
            status = _health_icon(n)
            lines.append(
                f"{status} <b>{n['name']}</b>{primary} · {uptime} · "
                f"<code>{_short_host(n['host'], 28)}</code>"
            )
        if len(nodes) > 15:
            lines.append(f"… и ещё <b>{len(nodes) - 15}</b> записей в БД")
    return "\n".join(lines)


_NODES_KB_LIMIT = 12


def nodes_list_kb(nodes: list, *, sync_disabled: bool = False) -> "InlineKeyboardMarkup":
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    sync_label = (
        "▶️ Включить автосинк"
        if sync_disabled
        else "⏸ Выключить автосинк"
    )
    rows = [
        [InlineKeyboardButton(text=sync_label, callback_data="adm:nodes:sync_toggle")],
        [InlineKeyboardButton(text="➕ Добавить ноду", callback_data="adm:node:add")],
    ]
    shown = 0
    seen_hosts: set[str] = set()
    for n in nodes:
        if shown >= _NODES_KB_LIMIT:
            break
        host_key = nodes_db.normalize_node_host(n.get("host") or "")
        if host_key in seen_hosts:
            continue
        seen_hosts.add(host_key)
        icon = _health_icon(n)
        primary = "★ " if n.get("is_primary") else ""
        rows.append([InlineKeyboardButton(
            text=f"{icon} {primary}{n['name']}",
            callback_data=f"adm:node:{n['id']}",
        )])
        shown += 1
    unique_hosts = len({nodes_db.normalize_node_host(n.get("host") or "") for n in nodes if n.get("host")})
    dupes = len(nodes) - unique_hosts
    if dupes > 0:
        rows.append([InlineKeyboardButton(
            text=f"🧹 Очистить дубликаты ({dupes})",
            callback_data="adm:nodes:dedupe",
        )])
    rows += [
        [InlineKeyboardButton(text="🔄 Синхронизировать вторичные", callback_data="adm:nodes:sync")],
        [InlineKeyboardButton(text="🩺 Проверить все ноды", callback_data="adm:nodes:health")],
        [InlineKeyboardButton(text="« Админ-панель", callback_data="adm:menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _node_auth_summary(node: dict) -> str:
    if (node.get("token") or "").strip():
        return "API token"
    if (node.get("username") or "").strip() or (node.get("password") or "").strip():
        return "login + password"
    return "не задано"


def node_edit_menu_kb(node_id: int) -> "InlineKeyboardMarkup":
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🏷 Название",
            callback_data=f"adm:node:edit_field:name:{node_id}",
        )],
        [InlineKeyboardButton(
            text="🌐 Host / путь (URL)",
            callback_data=f"adm:node:edit_field:host:{node_id}",
        )],
        [InlineKeyboardButton(
            text="🔑 API (token / login+pass)",
            callback_data=f"adm:node:edit_field:api:{node_id}",
        )],
        [InlineKeyboardButton(
            text="✏️ Всё целиком",
            callback_data=f"adm:node:edit_field:all:{node_id}",
        )],
        [InlineKeyboardButton(
            text="« Назад к ноде",
            callback_data=f"adm:node:{node_id}",
        )],
    ])


def node_edit_menu_text(node: dict) -> str:
    name = html.escape(str(node.get("name") or f"#{node.get('id')}"))
    host = html.escape(_short_host(str(node.get("host") or ""), 64))
    auth = _node_auth_summary(node)
    return (
        "✏️ <b>Редактирование ноды</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Название: <b>{name}</b>\n"
        f"Host: <code>{host}</code>\n"
        f"API: <b>{auth}</b>\n\n"
        "Выберите, что хотите изменить:"
    )


def node_wizard_cancel_kb() -> "InlineKeyboardMarkup":
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="« Отмена", callback_data="adm:node:cancel")],
    ])


def node_detail_kb(node: dict) -> "InlineKeyboardMarkup":
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    nid = node["id"]
    rows = [
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"adm:node:edit:{nid}")],
        [InlineKeyboardButton(text="🩺 Проверить", callback_data=f"adm:node:health:{nid}")],
    ]
    if not node.get("is_primary"):
        rows.append([InlineKeyboardButton(
            text="★ Сделать основной",
            callback_data=f"adm:node:primary:{nid}",
        )])
    if node.get("is_enabled"):
        rows.append([InlineKeyboardButton(
            text="⭕ Отвязать бота от панели",
            callback_data=f"adm:node:bind:0:{nid}",
        )])
    else:
        rows.append([InlineKeyboardButton(
            text="🔗 Привязать бота к панели",
            callback_data=f"adm:node:bind:1:{nid}",
        )])
    rows.append([InlineKeyboardButton(
        text="🗑 Удалить",
        callback_data=f"adm:node:del:{nid}",
    )])
    rows.append([InlineKeyboardButton(text="« К списку", callback_data="adm:nodes")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def node_detail_text(node: dict) -> str:
    uptime = await _uptime_str(node["id"])
    checked = (node.get("last_health_check_at") or "—")[:19]
    synced = (node.get("last_sync_at") or "—")[:19]
    err = node.get("last_health_error") or node.get("last_sync_error") or "—"
    is_primary = bool(node.get("is_primary"))
    role_hint = (
        "Создание клиентов, продление, ссылка подписки"
        if is_primary
        else "Синхронизация expiry / трафика / enable / удаление"
    )
    lines = [
        f"🖧 <b>{node['name']}</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Роль: {'★ Основная' if is_primary else 'Вторичная'}",
        f"<i>{role_hint}</i>",
        f"Статус: {_health_icon(node)} "
        f"{'online' if node.get('is_healthy') else 'offline'}",
        f"Host: <code>{_short_host(node['host'], 64)}</code>",
    ]
    if is_primary:
        lines.append("Инбаунды подписки: <i>управляются в «Дефолт-подписка»</i>")
    lines += [
        f"Привязка бота: {'✅ активна' if node.get('is_enabled') else '⭕ отвязана'}",
        "<i>Отвязка не выключает панель 3x-ui — бот просто не синхронизирует её.</i>",
        "",
        f"Uptime 24h: <b>{uptime}</b>",
        f"Latency: <b>{node.get('health_latency_ms') or '—'}</b> ms",
        f"Последняя проверка: {checked}",
        f"Последний синк: {synced}",
        f"Ошибка: <code>{str(err)[:200]}</code>",
    ]
    return "\n".join(lines)


def _env_inbounds_display() -> str:
    return ", ".join(str(x) for x in settings.subscription_inbound_ids())


async def _inbounds_differs_from_env() -> bool:
    env_ids = settings.subscription_inbound_ids()
    current_ids = await get_subscription_inbound_ids()
    if current_ids != env_ids:
        return True
    stored = await get_setting(SETTING_SUBSCRIPTION_INBOUNDS)
    return bool(stored and stored.strip())


async def inbounds_page_text() -> str:
    current = await get_subscription_inbounds_display()
    env_display = _env_inbounds_display()
    primary = await nodes_db.get_primary_node()
    primary_name = (primary or {}).get("name") or "—"
    lines = [
        "📡 <b>Inbounds подписки</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Текущие ID: <code>{current or '—'}</code>",
        f"В .env: <code>{env_display}</code>",
        f"★ Основная нода: <b>{primary_name}</b>",
        "",
        "<i>Используются при создании новых клиентов на основной панели.</i>",
        "<i>На вторичные ноды уходят через синхронизацию панели.</i>",
        "",
        "Изменение не перепривязывает уже созданных клиентов —",
        "при необходимости запустите «Синхронизация нод».",
    ]
    if not primary or not (primary.get("id") or 0):
        lines += [
            "",
            "⚠️ Основная нода не настроена в БД — сначала добавьте ★ основную.",
        ]
    return "\n".join(lines)


async def _apply_subscription_inbounds(inbound_ids: list[int]) -> None:
    await set_subscription_inbound_ids(inbound_ids)
    primary = await nodes_db.get_primary_node()
    node_id = int((primary or {}).get("id") or 0)
    if node_id > 0:
        await nodes_db.update_node(node_id, inbound_ids=inbound_ids)


async def _node_will_be_primary(data: dict) -> bool:
    edit_id = data.get("node_edit_id")
    if edit_id:
        node = await nodes_db.get_node(edit_id)
        return bool(node and node.get("is_primary"))
    return await nodes_db.count_nodes() == 0


async def _save_node_from_draft(
    message: Message,
    state: FSMContext,
    *,
    inbound_ids: list[int],
) -> None:
    data = await state.get_data()
    draft = data.get("node_draft") or {}
    edit_id = data.get("node_edit_id")

    if edit_id:
        node_before = await nodes_db.get_node(edit_id)
        update_kwargs = dict(
            name=draft.get("name"),
            host=draft.get("host"),
            username=draft.get("username", ""),
            password=draft.get("password", ""),
            token=draft.get("token", ""),
        )
        if not (node_before or {}).get("is_primary"):
            update_kwargs["inbound_ids"] = []
        elif inbound_ids:
            update_kwargs["inbound_ids"] = inbound_ids
        try:
            await nodes_db.update_node(edit_id, **update_kwargs)
        except ValueError as e:
            await message.answer(
                f"❌ {html.escape(str(e))}",
                reply_markup=node_wizard_cancel_kb(),
            )
            return
        if (node_before or {}).get("is_primary") and inbound_ids:
            await set_subscription_inbound_ids(inbound_ids)
        old_host = normalize_xui_host((node_before or {}).get("host") or "")
        new_host = normalize_xui_host(draft.get("host") or "")
        if old_host and old_host != new_host:
            from services.panel_cache import drop_panel_cache_for_host

            drop_panel_cache_for_host(old_host)
        invalidate_api_cache(edit_id)
        node = await nodes_db.get_node(edit_id)
        await state.clear()
        await message.answer("✅ Нода обновлена.", reply_markup=node_detail_kb(node))
        return

    count = await nodes_db.count_nodes()
    is_primary = count == 0
    try:
        node_id = await nodes_db.create_node(
            name=draft["name"],
            host=draft["host"],
            username=draft.get("username", ""),
            password=draft.get("password", ""),
            token=draft.get("token", ""),
            inbound_ids=inbound_ids if is_primary else [],
            is_primary=is_primary,
        )
    except ValueError as e:
        await message.answer(f"❌ {e}")
        return
    if is_primary and inbound_ids:
        await set_subscription_inbound_ids(inbound_ids)
    await state.clear()
    node = await nodes_db.get_node(node_id)
    await message.answer(
        f"✅ Нода <b>{node['name']}</b> добавлена"
        + (" как ★ основная." if is_primary else " как вторичная."),
        reply_markup=node_detail_kb(node),
    )


async def _proceed_after_node_auth(message: Message, state: FSMContext) -> None:
    await _save_node_from_draft(message, state, inbound_ids=[])


@router.callback_query(F.data == "adm:nodes")
async def cb_nodes_list(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.clear()
    text, nodes, sync_disabled = await _nodes_list_bundle()
    await safe_cb_answer(cb)
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data == "adm:nodes:sync_toggle")
async def cb_nodes_sync_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return

    was_disabled = await bot_settings_db.is_sync_disabled()
    await bot_settings_db.set_sync_disabled(not was_disabled)

    if was_disabled:
        await start_secondary_sync_workers()
        await safe_cb_answer(cb, "Автосинк включён")
    else:
        await stop_secondary_sync_workers()
        await safe_cb_answer(
            cb,
            "Автосинк выключен. Выдача и продление на главной без изменений.",
            show_alert=True,
        )

    text, nodes, sync_disabled = await _nodes_list_bundle()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


async def _show_inbounds_page(cb: CallbackQuery) -> None:
    differs = await _inbounds_differs_from_env()
    await send_or_edit(
        cb,
        await inbounds_page_text(),
        admin_inbounds_kb(differs_from_env=differs),
    )


@router.callback_query(F.data == "adm:inbounds")
async def cb_inbounds_page(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.clear()
    await safe_cb_answer(cb)
    await _show_inbounds_page(cb)


@router.callback_query(F.data == "adm:inbounds:reset_env")
async def cb_inbounds_reset_env(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.clear()
    try:
        value = await reset_subscription_inbounds_to_env()
    except Exception as e:
        logger.exception("Inbounds reset to env failed: {}", e)
        await safe_cb_answer(cb, f"Ошибка: {str(e)[:80]}", show_alert=True)
        return
    await safe_cb_answer(cb, f"Сброшено: {value}")
    await _show_inbounds_page(cb)


@router.callback_query(F.data == "adm:inbounds:edit")
async def cb_inbounds_edit(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    primary = await nodes_db.get_primary_node()
    if not primary or not int((primary.get("id") or 0)):
        await safe_cb_answer(cb, "Сначала добавьте ★ основную ноду", show_alert=True)
        return
    current = await get_subscription_inbounds_display()
    await state.set_state(AdminStates.waiting_inbounds)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        "✏️ <b>Inbounds подписки</b>\n\n"
        f"Сейчас: <code>{current or '—'}</code>\n\n"
        "Введите новые ID через запятую.\n"
        "Пример: <code>1,16</code>",
        node_wizard_cancel_kb(),
    )


@router.message(AdminStates.waiting_inbounds)
async def msg_inbounds_edit(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    raw = (message.text or "").strip()
    if not re.fullmatch(r"[\d,\s]+", raw):
        await message.answer(
            "Формат: 1,16",
            reply_markup=node_wizard_cancel_kb(),
        )
        return
    ids = nodes_db.parse_inbound_ids(raw)
    if not ids:
        await message.answer(
            "Укажите хотя бы один inbound ID.",
            reply_markup=node_wizard_cancel_kb(),
        )
        return
    try:
        await _apply_subscription_inbounds(ids)
    except ValueError as e:
        await message.answer(f"❌ {e}", reply_markup=node_wizard_cancel_kb())
        return
    await state.clear()
    value = ", ".join(str(x) for x in ids)
    differs = await _inbounds_differs_from_env()
    await message.answer(
        f"✅ Inbounds обновлены: <code>{value}</code>",
        reply_markup=admin_inbounds_kb(differs_from_env=differs),
    )


@router.callback_query(F.data == "adm:node:cancel")
async def cb_node_wizard_cancel(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    data = await state.get_data()
    edit_id = data.get("node_edit_id")
    inbound_edit = await state.get_state() == AdminStates.waiting_inbounds.state
    await state.clear()
    await safe_cb_answer(cb, "Отменено")
    if inbound_edit:
        await _show_inbounds_page(cb)
        return
    if edit_id:
        node = await nodes_db.get_node(edit_id)
        if node:
            await send_or_edit(cb, await node_detail_text(node), node_detail_kb(node))
            return
    text, nodes, sync_disabled = await _nodes_list_bundle()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data.regexp(r"^adm:node:\d+$"))
async def cb_node_detail(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[2])
    node = await nodes_db.get_node(node_id)
    if not node:
        await safe_cb_answer(cb, "Нода не найдена", show_alert=True)
        return
    await safe_cb_answer(cb)
    await send_or_edit(cb, await node_detail_text(node), node_detail_kb(node))


@router.callback_query(F.data == "adm:node:add")
async def cb_node_add(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.waiting_node_name)
    await state.update_data(node_edit_id=None, node_edit_field=None, node_draft={})
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        "➕ <b>Новая нода</b>\n\n"
        "Первая нода станет ★ основной (с инбаундами подписки).\n"
        "Остальные — вторичные (только синк и удаление).\n\n"
        "Название (например NL, US):",
        node_wizard_cancel_kb(),
    )


@router.callback_query(F.data.regexp(r"^adm:node:edit:\d+$"))
async def cb_node_edit(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[3])
    node = await nodes_db.get_node(node_id)
    if not node:
        await safe_cb_answer(cb, "Не найдена", show_alert=True)
        return
    await state.clear()
    await safe_cb_answer(cb)
    await send_or_edit(cb, node_edit_menu_text(node), node_edit_menu_kb(node_id))


@router.callback_query(F.data.regexp(r"^adm:node:edit_field:(name|host|api|all):\d+$"))
async def cb_node_edit_field(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    parts = cb.data.split(":")
    field = parts[3]
    node_id = int(parts[4])
    node = await nodes_db.get_node(node_id)
    if not node:
        await safe_cb_answer(cb, "Не найдена", show_alert=True)
        return
    await state.update_data(
        node_edit_id=node_id,
        node_edit_field=field,
        node_draft=dict(node),
    )
    await safe_cb_answer(cb)
    safe_name = html.escape(str(node.get("name") or f"#{node_id}"))
    if field == "name":
        await state.set_state(AdminStates.waiting_node_name)
        await send_or_edit(
            cb,
            f"🏷 <b>Название ноды</b>\n\nСейчас: <b>{safe_name}</b>\n\nВведите новое название:",
            node_wizard_cancel_kb(),
        )
    elif field == "host":
        await state.set_state(AdminStates.waiting_node_host)
        safe_host = html.escape(str(node.get("host") or ""))
        await send_or_edit(
            cb,
            f"🌐 <b>Host / путь (URL)</b>\n\n"
            f"Сейчас: <code>{safe_host}</code>\n\n"
            "Введите новый полный URL (без /panel):",
            node_wizard_cancel_kb(),
        )
    elif field == "api":
        await state.set_state(AdminStates.waiting_node_token)
        await send_or_edit(
            cb,
            f"🔑 <b>API-доступ для {safe_name}</b>\n\n"
            f"Сейчас: <b>{_node_auth_summary(node)}</b>\n\n"
            "API token (или <code>-</code> для login/password):",
            node_wizard_cancel_kb(),
        )
    else:
        await state.set_state(AdminStates.waiting_node_name)
        await send_or_edit(
            cb,
            f"✏️ Редактирование <b>{safe_name}</b>\n\nНовое название:",
            node_wizard_cancel_kb(),
        )


@router.message(AdminStates.waiting_node_name)
async def msg_node_name(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    name = (message.text or "").strip()
    if not name:
        await message.answer("Введите название.", reply_markup=node_wizard_cancel_kb())
        return
    data = await state.get_data()
    edit_id = data.get("node_edit_id")
    edit_field = data.get("node_edit_field")
    if edit_id and edit_field == "name":
        await nodes_db.update_node(edit_id, name=name)
        await state.clear()
        node = await nodes_db.get_node(edit_id)
        await message.answer(
            f"✅ Название обновлено: <b>{html.escape(str(node['name']))}</b>",
            reply_markup=node_detail_kb(node),
        )
        return
    draft = data.get("node_draft") or {}
    draft["name"] = name
    await state.update_data(node_draft=draft)
    await state.set_state(AdminStates.waiting_node_host)
    await message.answer(
        f"Host панели 3x-ui для <b>{html.escape(name)}</b>:\n(HTTPS URL без /panel)",
        reply_markup=node_wizard_cancel_kb(),
    )


@router.message(AdminStates.waiting_node_host)
async def msg_node_host(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    host = (message.text or "").strip()
    if not host.startswith("http"):
        await message.answer(
            "Укажите полный URL, например https://node.example.com/secret",
            reply_markup=node_wizard_cancel_kb(),
        )
        return
    data = await state.get_data()
    edit_id = data.get("node_edit_id")
    edit_field = data.get("node_edit_field")
    if edit_id and edit_field == "host":
        node_before = await nodes_db.get_node(edit_id)
        try:
            await nodes_db.update_node(edit_id, host=host)
        except ValueError as e:
            await message.answer(
                f"❌ {html.escape(str(e))}",
                reply_markup=node_wizard_cancel_kb(),
            )
            return
        old_host = normalize_xui_host((node_before or {}).get("host") or "")
        new_host = normalize_xui_host(host)
        if old_host and old_host != new_host:
            from services.panel_cache import drop_panel_cache_for_host

            drop_panel_cache_for_host(old_host)
        invalidate_api_cache(edit_id)
        await state.clear()
        node = await nodes_db.get_node(edit_id)
        await message.answer(
            f"✅ Host / путь обновлён:\n<code>{html.escape(_short_host(str(node['host']), 64))}</code>",
            reply_markup=node_detail_kb(node),
        )
        return
    draft = data.get("node_draft") or {}
    draft["host"] = host
    await state.update_data(node_draft=draft)
    await state.set_state(AdminStates.waiting_node_token)
    await message.answer(
        "API token (или <code>-</code> для login/password):",
        parse_mode="HTML",
        reply_markup=node_wizard_cancel_kb(),
    )


@router.message(AdminStates.waiting_node_token)
async def msg_node_token(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    raw = (message.text or "").strip()
    data = await state.get_data()
    draft = data.get("node_draft") or {}
    if raw == "-":
        draft["token"] = ""
        await state.update_data(node_draft=draft)
        await state.set_state(AdminStates.waiting_node_login)
        await message.answer("Username панели:", reply_markup=node_wizard_cancel_kb())
        return
    edit_id = data.get("node_edit_id")
    edit_field = data.get("node_edit_field")
    if edit_id and edit_field == "api":
        await nodes_db.update_node(edit_id, token=raw, username="", password="")
        invalidate_api_cache(edit_id)
        await state.clear()
        node = await nodes_db.get_node(edit_id)
        await message.answer(
            "✅ API-доступ обновлён (token).",
            reply_markup=node_detail_kb(node),
        )
        return
    draft["token"] = raw
    draft["username"] = ""
    draft["password"] = ""
    await state.update_data(node_draft=draft)
    await _proceed_after_node_auth(message, state)


@router.message(AdminStates.waiting_node_login)
async def msg_node_login(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    draft = (await state.get_data()).get("node_draft") or {}
    draft["username"] = (message.text or "").strip()
    await state.update_data(node_draft=draft)
    await state.set_state(AdminStates.waiting_node_password)
    await message.answer("Password:", reply_markup=node_wizard_cancel_kb())


@router.message(AdminStates.waiting_node_password)
async def msg_node_password(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    draft = data.get("node_draft") or {}
    draft["password"] = message.text or ""
    edit_id = data.get("node_edit_id")
    edit_field = data.get("node_edit_field")
    if edit_id and edit_field == "api":
        await nodes_db.update_node(
            edit_id,
            username=draft.get("username", ""),
            password=draft["password"],
            token="",
        )
        invalidate_api_cache(edit_id)
        await state.clear()
        node = await nodes_db.get_node(edit_id)
        await message.answer(
            "✅ API-доступ обновлён (login + password).",
            reply_markup=node_detail_kb(node),
        )
        return
    await state.update_data(node_draft=draft)
    await _proceed_after_node_auth(message, state)


@router.message(AdminStates.waiting_node_inbounds)
async def msg_node_inbounds(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    raw = (message.text or "").strip()
    if not re.fullmatch(r"[\d,\s]+", raw):
        await message.answer("Формат: 1,16", reply_markup=node_wizard_cancel_kb())
        return
    ids = nodes_db.parse_inbound_ids(raw)
    if not ids:
        await message.answer(
            "Укажите хотя бы один inbound ID.",
            reply_markup=node_wizard_cancel_kb(),
        )
        return

    await _save_node_from_draft(message, state, inbound_ids=ids)


@router.callback_query(F.data.startswith("adm:node:health:"))
async def cb_node_health(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[3])
    node = await nodes_db.get_node(node_id)
    if not node:
        await safe_cb_answer(cb, "Не найдена", show_alert=True)
        return
    await safe_cb_answer(cb, "Проверяем…")
    result = await check_node_health(node)
    node = await nodes_db.get_node(node_id)
    status = "online" if result.get("ok") else "offline"
    await send_or_edit(
        cb,
        await node_detail_text(node) + f"\n\n🩺 Проверка: <b>{status}</b>",
        node_detail_kb(node),
    )


@router.callback_query(F.data.startswith("adm:node:retry_alert:"))
async def cb_node_retry_alert(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[3])
    node = await nodes_db.get_node(node_id)
    if not node:
        await safe_cb_answer(cb, "Нода не найдена в базе данных", show_alert=True)
        return

    from datetime import datetime
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    from services.node_alerts import _short_host, set_node_last_healthy

    invalidate_api_cache(node_id)
    await safe_cb_answer(cb, "Проверяем доступность панели…")

    result = await check_node_health(node, timeout_sec=15.0)
    is_ok = bool(result.get("ok"))
    node = await nodes_db.get_node(node_id) or node

    name = node.get("name") or f"#{node_id}"
    host = _short_host(str(node.get("host") or ""))
    is_primary = bool(node.get("is_primary"))
    check_time = datetime.now().strftime("%H:%M:%S")

    if is_ok:
        set_node_last_healthy(node_id, True)
        if is_primary:
            from services.primary_gate import apply_primary_health_results
            await apply_primary_health_results([result])
        else:
            from services.secondary_node_notice import invalidate_secondary_node_notice_cache
            invalidate_secondary_node_notice_cache()

        lat = result.get("latency_ms")
        lat_text = f" (задержка: {lat} мс)" if lat is not None else ""
        recovery_details = (
            "<i>Бот для пользователей полностью разблокирован.</i>"
            if is_primary
            else "<i>Синхронизация и доступ к панели успешно восстановлены.</i>"
        )
        text = (
            "🟢 <b>Нода успешно восстановлена</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"Нода: <b>{name}</b>\n"
            f"Host: <code>{host}</code>\n"
            f"Статус: <b>online</b>{lat_text}\n"
            f"Проверено в: <b>{check_time}</b>\n\n"
            f"{recovery_details}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text="🔄 Проверить снова",
                callback_data=f"adm:node:retry_alert:{node_id}",
            )],
            [InlineKeyboardButton(
                text="⚙️ Управление нодой",
                callback_data=f"adm:node:{node_id}",
            )],
        ])
        await send_or_edit(cb, text, kb)
        await safe_cb_answer(cb, f"✅ Нода {name} доступна! Доступ восстановлен.", show_alert=True)
    else:
        err = (result.get("error") or "недоступна")[:300]
        prefix = "🔴 <b>★ Primary всё ещё недоступна</b>" if is_primary else "🔴 <b>Нода всё ещё недоступна</b>"
        consequence = (
            "<i>Бот для пользователей заблокирован до восстановления панели.</i>"
            if is_primary
            else "<i>Синхронизация с этой панелью может не работать. Основной бот продолжает работу.</i>"
        )
        text = (
            f"{prefix}\n"
            "━━━━━━━━━━━━━━━━\n\n"
            f"Нода: <b>{name}</b>\n"
            f"Host: <code>{host}</code>\n"
            f"Ошибка: <code>{err}</code>\n"
            f"Проверено в: <b>{check_time}</b>\n\n"
            f"{consequence}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text="🔄 Повторить проверку",
                callback_data=f"adm:node:retry_alert:{node_id}",
            )],
            [InlineKeyboardButton(
                text="⚙️ Управление нодой",
                callback_data=f"adm:node:{node_id}",
            )],
        ])
        await send_or_edit(cb, text, kb)
        await safe_cb_answer(cb, f"❌ Нода {name} недоступна: {err[:80]}", show_alert=True)


@router.callback_query(F.data == "adm:nodes:dedupe")
async def cb_nodes_dedupe(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await safe_cb_answer(cb, "Очищаем дубликаты…")
    stats = await nodes_db.dedupe_nodes()
    nodes = await nodes_db.list_nodes()
    text = (
        "🧹 <b>Дубликаты очищены</b>\n\n"
        f"Было записей: <b>{stats['before']}</b>\n"
        f"Удалено: <b>{stats['removed']}</b>\n"
        f"Осталось: <b>{stats['after']}</b>"
    )
    sync_disabled = await bot_settings_db.is_sync_disabled()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data == "adm:nodes:health")
async def cb_nodes_health_all(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await safe_cb_answer(cb, "Запущена проверка нод…")
    await send_or_edit(
        cb,
        "🩺 <b>Проверка доступности всех нод 3x-ui...</b>\n\n"
        "<i>Пингуем серверы и проверяем API, пожалуйста, подождите...</i>",
    )
    results = await check_all_nodes_health()
    healthy_cnt = sum(1 for r in results if r.get("ok"))
    total_cnt = len(results)

    report_lines = []
    if total_cnt > 0 and healthy_cnt == total_cnt:
        report_lines.append(f"✅ <b>Все ноды доступны ({healthy_cnt}/{total_cnt})!</b>")
    else:
        report_lines.append(f"⚠️ <b>Результат проверки: {healthy_cnt} из {total_cnt} нод онлайн</b>")

    report_lines.append("")
    for r in results:
        name = r.get("name") or f"Нода #{r.get('node_id')}"
        if r.get("ok"):
            lat = r.get("latency_ms")
            lat_str = f" · {lat} ms" if lat is not None else ""
            report_lines.append(f"🟢 <b>{name}</b> — онлайн{lat_str}")
        else:
            err = r.get("error") or "не отвечает"
            report_lines.append(f"🔴 <b>{name}</b> — ошибка: <i>{err[:60]}</i>")

    report_box = "\n".join(report_lines)
    text, nodes, sync_disabled = await _nodes_list_bundle()
    full_text = f"{report_box}\n━━━━━━━━━━━━━━━━\n\n{text}"
    await send_or_edit(cb, full_text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data == "adm:nodes:sync")
async def cb_nodes_sync(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await safe_cb_answer(cb, "Синхронизация…")
    await send_or_edit(cb, "⏳ Синхронизация вторичных нод…")
    try:
        stats = await sync_all_secondary_nodes(force=True)
        text = (
            "✅ <b>Синхронизация завершена</b>\n\n"
            f"Подписок в БД: {stats['subs']}\n"
            f"Основная: создано {stats.get('primary_created', 0)}, "
            f"обновлено {stats.get('primary_updated', 0)}, "
            f"лишних удалено {stats.get('primary_orphans_purged', 0)}\n"
            f"delOrphans: нод {stats['nodes']}, "
            f"удалено {stats.get('purged', 0)}\n"
            f"Ошибок: {stats['failed']}"
            )
    except Exception as e:
        logger.exception("Manual sync failed: {}", e)
        text = f"❌ Ошибка синхронизации: <code>{str(e)[:120]}</code>"
    sync_disabled = await bot_settings_db.is_sync_disabled()
    nodes = await nodes_db.list_nodes()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data.startswith("adm:node:bind:"))
async def cb_node_bind_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    parts = cb.data.split(":")
    bound_flag = parts[3] == "1"
    node_id = int(parts[4])
    ok, msg = await nodes_db.set_node_bot_bound(node_id, bound=bound_flag)
    if not ok:
        await safe_cb_answer(cb, msg, show_alert=True)
        node = await nodes_db.get_node(node_id)
        if node:
            await send_or_edit(cb, await node_detail_text(node), node_detail_kb(node))
        return
    await safe_cb_answer(cb, "Привязка обновлена")
    node = await nodes_db.get_node(node_id)
    if node:
        await send_or_edit(cb, await node_detail_text(node), node_detail_kb(node))


@router.callback_query(F.data.startswith("adm:node:primary:"))
async def cb_node_set_primary(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[3])
    ok, msg = await nodes_db.set_primary_node(node_id)
    await safe_cb_answer(cb, "Основная нода обновлена" if ok else msg, show_alert=not ok)
    text, nodes, sync_disabled = await _nodes_list_bundle()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))


@router.callback_query(F.data.startswith("adm:node:del:"))
async def cb_node_delete(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    node_id = int(cb.data.split(":")[3])
    ok, msg = await nodes_db.delete_node(node_id)
    if not ok:
        await safe_cb_answer(cb, msg, show_alert=True)
        return
    await safe_cb_answer(cb, "Удалено")
    text, nodes, sync_disabled = await _nodes_list_bundle()
    await send_or_edit(cb, text, nodes_list_kb(nodes, sync_disabled=sync_disabled))