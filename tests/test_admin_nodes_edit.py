"""Тесты точечного редактирования настроек ноды в админ-меню."""
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

import bot.admin_nodes as admin_nodes_mod
import db.connection as db_conn
import db.database as db_mod
import db.xui_nodes as nodes_db
from config.settings import settings


ADMIN_ID = 111222


def _make_fsm() -> FSMContext:
    storage = MemoryStorage()
    return FSMContext(storage=storage, key=StorageKey(bot_id=1, chat_id=ADMIN_ID, user_id=ADMIN_ID))


def _make_cb(data: str) -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(id=ADMIN_ID),
        data=data,
        message=AsyncMock(),
        answer=AsyncMock(),
    )


def _make_msg(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(id=ADMIN_ID),
        text=text,
        answer=AsyncMock(),
    )


@pytest.fixture(autouse=True)
async def _setup_isolated_bot_db(monkeypatch):
    tmp_dir = Path(__file__).resolve().parent.parent / ".test_tmp"
    tmp_dir.mkdir(exist_ok=True)
    db_file = tmp_dir / f"admin_nodes_edit_{uuid.uuid4().hex}.db"
    await db_conn.close_connection()
    monkeypatch.setattr(db_conn, "DB_PATH", str(db_file))
    monkeypatch.setattr(db_mod, "DB_PATH", str(db_file))
    monkeypatch.setattr(nodes_db, "_INIT_DONE", False)
    monkeypatch.setattr(nodes_db, "_INIT_IN_PROGRESS", False)
    import services.crypto as crypto_mod
    monkeypatch.setattr(crypto_mod, "_cached_fernet", None)
    monkeypatch.setattr(crypto_mod, "_cached_candidates", None)
    monkeypatch.setattr(settings, "SECRET_KEY", "pentest_test_secret_key_32chars_long_123456")
    monkeypatch.setattr(admin_nodes_mod, "is_admin", lambda uid: uid == ADMIN_ID)
    await db_mod.init_db()
    try:
        yield
    finally:
        await db_conn.close_connection()
        for suffix in ("", "-wal", "-shm"):
            Path(f"{db_file}{suffix}").unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_edit_menu_shows_selective_buttons_and_hides_secrets():
    node_id = await nodes_db.create_node(
        name="PL",
        host="https://mirror4.example.com/secretpath",
        token="super_secret_api_token_123",
        is_primary=False,
    )
    state = _make_fsm()
    cb = _make_cb(f"adm:node:edit:{node_id}")

    await admin_nodes_mod.cb_node_edit(cb, state)

    call = cb.message.edit_text.call_args or cb.message.answer.call_args
    assert call is not None
    text = call.args[0]
    kb = call.kwargs["reply_markup"]
    callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]

    assert "super_secret_api_token_123" not in text
    assert "API token" in text
    assert f"adm:node:edit_field:name:{node_id}" in callbacks
    assert f"adm:node:edit_field:host:{node_id}" in callbacks
    assert f"adm:node:edit_field:api:{node_id}" in callbacks
    assert f"adm:node:edit_field:all:{node_id}" in callbacks
    assert f"adm:node:{node_id}" in callbacks
    assert await state.get_state() is None


@pytest.mark.asyncio
async def test_selective_edit_name_preserves_other_fields():
    node_id = await nodes_db.create_node(
        name="PL",
        host="https://mirror4.example.com/oldpath",
        token="tok_keep_me",
        inbound_ids=[1, 2],
        is_primary=True,
    )
    state = _make_fsm()

    await admin_nodes_mod.cb_node_edit_field(_make_cb(f"adm:node:edit_field:name:{node_id}"), state)
    msg = _make_msg("PL-New")
    await admin_nodes_mod.msg_node_name(msg, state)

    node = await nodes_db.get_node(node_id)
    assert node["name"] == "PL-New"
    assert node["host"] == "https://mirror4.example.com/oldpath"
    assert node["token"] == "tok_keep_me"
    assert node["inbound_ids"] == "1,2"
    assert await state.get_state() is None
    assert "Название обновлено" in msg.answer.call_args.args[0]


@pytest.mark.asyncio
async def test_selective_edit_host_updates_and_rejects_duplicate(monkeypatch):
    invalidated = []
    monkeypatch.setattr(admin_nodes_mod, "invalidate_api_cache", lambda nid: invalidated.append(nid))

    await nodes_db.create_node(
        name="DE",
        host="https://de.example.com/panel1",
        token="tok_de",
        is_primary=False,
    )
    node_id = await nodes_db.create_node(
        name="PL",
        host="https://pl.example.com/old",
        token="tok_pl",
        inbound_ids=[5],
        is_primary=True,
    )
    state = _make_fsm()

    await admin_nodes_mod.cb_node_edit_field(_make_cb(f"adm:node:edit_field:host:{node_id}"), state)

    # Дубликат host отклоняется без падения и не сбрасывает state
    dup_msg = _make_msg("https://de.example.com/panel1")
    await admin_nodes_mod.msg_node_host(dup_msg, state)
    assert "❌" in dup_msg.answer.call_args.args[0]
    assert await state.get_state() is not None

    # Валидный новый host сохраняется и инвалидирует кеш
    ok_msg = _make_msg("https://pl.example.com/newpath")
    await admin_nodes_mod.msg_node_host(ok_msg, state)

    node = await nodes_db.get_node(node_id)
    assert node["host"] == "https://pl.example.com/newpath"
    assert node["name"] == "PL"
    assert node["token"] == "tok_pl"
    assert node["inbound_ids"] == "5"
    assert invalidated == [node_id]
    assert await state.get_state() is None
    assert "Host / путь обновлён" in ok_msg.answer.call_args.args[0]


@pytest.mark.asyncio
async def test_selective_edit_api_token_and_login_password(monkeypatch):
    invalidated = []
    monkeypatch.setattr(admin_nodes_mod, "invalidate_api_cache", lambda nid: invalidated.append(nid))

    node_id = await nodes_db.create_node(
        name="NL",
        host="https://nl.example.com/p",
        username="old_user",
        password="old_pass",
        token="",
        is_primary=False,
    )
    state = _make_fsm()

    # Смена на token
    await admin_nodes_mod.cb_node_edit_field(_make_cb(f"adm:node:edit_field:api:{node_id}"), state)
    tok_msg = _make_msg("new_token_xyz")
    await admin_nodes_mod.msg_node_token(tok_msg, state)

    node = await nodes_db.get_node(node_id)
    assert node["name"] == "NL"
    assert node["host"] == "https://nl.example.com/p"
    assert node["token"] == "new_token_xyz"
    assert node["username"] == ""
    assert node["password"] == ""
    assert invalidated == [node_id]
    assert "token" in tok_msg.answer.call_args.args[0]

    # Смена обратно на login + password через '-'
    await admin_nodes_mod.cb_node_edit_field(_make_cb(f"adm:node:edit_field:api:{node_id}"), state)
    await admin_nodes_mod.msg_node_token(_make_msg("-"), state)
    await admin_nodes_mod.msg_node_login(_make_msg("new_admin"), state)
    pwd_msg = _make_msg("new_secret")
    await admin_nodes_mod.msg_node_password(pwd_msg, state)

    node = await nodes_db.get_node(node_id)
    assert node["name"] == "NL"
    assert node["host"] == "https://nl.example.com/p"
    assert node["token"] == ""
    assert node["username"] == "new_admin"
    assert node["password"] == "new_secret"
    assert invalidated == [node_id, node_id]
    assert "login + password" in pwd_msg.answer.call_args.args[0]


@pytest.mark.asyncio
async def test_full_edit_all_updates_fields_and_preserves_primary_inbounds():
    node_id = await nodes_db.create_node(
        name="PrimaryOld",
        host="https://p1.example.com/a",
        token="old_tok",
        inbound_ids=[1, 16],
        is_primary=True,
    )
    state = _make_fsm()

    await admin_nodes_mod.cb_node_edit_field(_make_cb(f"adm:node:edit_field:all:{node_id}"), state)
    await admin_nodes_mod.msg_node_name(_make_msg("PrimaryNew"), state)
    await admin_nodes_mod.msg_node_host(_make_msg("https://p1.example.com/b"), state)
    done_msg = _make_msg("new_tok")
    await admin_nodes_mod.msg_node_token(done_msg, state)

    node = await nodes_db.get_node(node_id)
    assert node["name"] == "PrimaryNew"
    assert node["host"] == "https://p1.example.com/b"
    assert node["token"] == "new_tok"
    assert node["inbound_ids"] == "1,16"
    assert await state.get_state() is None
    assert "Нода обновлена" in done_msg.answer.call_args.args[0]
