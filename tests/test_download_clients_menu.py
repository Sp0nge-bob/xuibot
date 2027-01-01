"""Тесты кнопки «Скачать Happ / INCY», справочника ссылок и обработчиков навигации."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse

import pytest

from bot.handlers import cb_download_app, cb_download_clients, cb_download_platform
from bot.keyboards import (
    download_client_choice_kb,
    download_platform_choice_kb,
    download_platform_links_kb,
    main_menu_kb,
)
from bot.messages import (
    download_clients_menu_text,
    download_platform_links_text,
    download_platform_menu_text,
)
from config.client_downloads import (
    CLIENT_DOWNLOADS,
    CLIENT_ORDER,
    get_client_catalog,
    get_platform_download,
)
from config.settings import settings
from ui.theme import BTN_DOWNLOAD_CLIENTS

_TRUSTED_PREFIXES = (
    "https://apps.apple.com/",
    "https://play.google.com/",
    "https://github.com/Happ-proxy/",
    "https://github.com/INCY-DEV/",
    "https://www.happ.su/",
    "https://incy.cc/",
)
_BLOCKED_TOKENS = ("id6783623643", "id6799917773", "com.happproxy")


def _all_buttons(kb):
    return [btn for row in kb.inline_keyboard for btn in row]


def _make_cb(data: str, user_id: int = 12345):
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=user_id),
        answer=AsyncMock(),
        message=SimpleNamespace(
            photo=None,
            document=None,
            text="prev",
            chat=SimpleNamespace(id=user_id),
            edit_text=AsyncMock(),
            answer=AsyncMock(),
            delete=AsyncMock(),
        ),
    )


def test_main_menu_has_full_width_download_button_at_bottom():
    variants = [
        main_menu_kb(),
        main_menu_kb(user_email="user@example.com"),
        main_menu_kb(trial_available=True, pending_tx_id="tx-123", user_email="a@b.co"),
    ]
    for kb in variants:
        last_row = kb.inline_keyboard[-1]
        assert len(last_row) == 1
        assert last_row[0].text == BTN_DOWNLOAD_CLIENTS
        assert last_row[0].callback_data == "dl_clients"


def test_all_catalog_urls_are_official_https_and_not_broken():
    assert tuple(CLIENT_DOWNLOADS.keys()) == CLIENT_ORDER
    for client_key in CLIENT_ORDER:
        catalog = get_client_catalog(client_key)
        assert catalog is not None
        assert catalog.site_url.startswith(_TRUSTED_PREFIXES)
        for plat in catalog.platforms:
            assert plat.options
            for opt in plat.options:
                assert opt.url.startswith("https://")
                assert urlparse(opt.url).scheme == "https"
                assert opt.url.startswith(_TRUSTED_PREFIXES), f"Untrusted URL: {opt.url}"
                for bad in _BLOCKED_TOKENS:
                    assert bad not in opt.url, f"Broken/blocked ID in {opt.url}"


def test_download_client_choice_kb_layout():
    kb = download_client_choice_kb()
    assert [b.callback_data for b in kb.inline_keyboard[0]] == ["dl_app:happ", "dl_app:incy"]
    assert kb.inline_keyboard[-1][0].callback_data == "main_menu"


@pytest.mark.parametrize("client_key", ["happ", "incy"])
def test_download_platform_choice_kb_has_five_platforms_and_ios_marker(client_key: str):
    kb = download_platform_choice_kb(client_key)
    # 2 + 2 + 1 grid + nav row
    assert [len(row) for row in kb.inline_keyboard] == [2, 2, 1, 2]
    all_btns = _all_buttons(kb)
    cbs = [b.callback_data for b in all_btns]
    for plat in ("ios", "android", "windows", "macos", "linux"):
        assert f"dl_plat:{client_key}:{plat}" in cbs
    ios_btn = next(b for b in all_btns if b.callback_data == f"dl_plat:{client_key}:ios")
    assert "⚠️ РФ" in ios_btn.text
    assert "dl_clients" in cbs
    assert "main_menu" in cbs


def test_ios_region_guide_button_and_text_toggle():
    guide = "https://my.caelixflow.com/ios-guide"
    for client_key in ("happ", "incy"):
        kb_with = download_platform_links_kb(client_key, "ios", ios_guide_url=guide)
        urls_with = [b.url for b in _all_buttons(kb_with) if b.url]
        assert guide in urls_with
        txt_with = download_platform_links_text(client_key, "ios", ios_guide_url=guide)
        assert guide in txt_with
        assert "недоступно" in txt_with.lower()

        kb_without = download_platform_links_kb(client_key, "ios", ios_guide_url="")
        urls_without = [b.url for b in _all_buttons(kb_without) if b.url]
        assert guide not in urls_without
        txt_without = download_platform_links_text(client_key, "ios", ios_guide_url="")
        assert "недоступно" in txt_without.lower()
        assert guide not in txt_without

        nav_cbs = [b.callback_data for b in kb_without.inline_keyboard[-1]]
        assert nav_cbs == [f"dl_app:{client_key}", "main_menu"]


def test_android_platform_details_for_happ_and_incy():
    happ_txt = download_platform_links_text("happ", "android")
    happ_urls = [b.url for b in _all_buttons(download_platform_links_kb("happ", "android")) if b.url]
    assert "google play" in happ_txt.lower()
    assert "недоступно" in happ_txt.lower()
    assert any("Happ.apk" in u for u in happ_urls)
    assert all("com.happproxy" not in u for u in happ_urls)

    incy_txt = download_platform_links_text("incy", "android")
    incy_urls = [b.url for b in _all_buttons(download_platform_links_kb("incy", "android")) if b.url]
    assert "google play" in incy_txt.lower()
    assert any("llc.itdev.incy" in u for u in incy_urls)
    assert any("Incy.apk" in u for u in incy_urls)


def test_screen_text_helpers_basic():
    menu_txt = download_clients_menu_text(ios_guide_url="https://example.test/ios")
    assert "Happ" in menu_txt and "INCY" in menu_txt
    assert "https://example.test/ios" in menu_txt

    plat_txt = download_platform_menu_text("happ")
    assert "Happ" in plat_txt
    assert "⚠️ РФ" in plat_txt

    assert get_platform_download("happ", "unknown") is None


@pytest.mark.asyncio
async def test_download_handlers_flow_and_validation(monkeypatch):
    monkeypatch.setattr(settings, "IOSHAPPBLOCKED", "https://example.test/ios-guide")

    with patch("bot.ui_helpers.get_secondary_node_notice", new_callable=AsyncMock, return_value=""):
        cb1 = _make_cb("dl_clients")
        await cb_download_clients(cb1)
        cb1.answer.assert_awaited_once()
        cb1.message.edit_text.assert_awaited_once()
        assert "Happ" in cb1.message.edit_text.call_args.args[0]

        cb2 = _make_cb("dl_app:happ")
        await cb_download_app(cb2)
        cb2.message.edit_text.assert_awaited_once()
        assert "Скачать Happ" in cb2.message.edit_text.call_args.args[0]

        cb3 = _make_cb("dl_plat:happ:ios")
        await cb_download_platform(cb3)
        cb3.message.edit_text.assert_awaited_once()
        sent_text = cb3.message.edit_text.call_args.args[0]
        assert "Happ для iOS" in sent_text
        assert "https://example.test/ios-guide" in sent_text

        cb_bad_app = _make_cb("dl_app:unknown")
        await cb_download_app(cb_bad_app)
        cb_bad_app.message.edit_text.assert_not_awaited()
        assert cb_bad_app.answer.call_args.kwargs.get("show_alert") is True

        cb_bad_plat = _make_cb("dl_plat:happ:bad")
        await cb_download_platform(cb_bad_plat)
        cb_bad_plat.message.edit_text.assert_not_awaited()
        assert cb_bad_plat.answer.call_args.kwargs.get("show_alert") is True
