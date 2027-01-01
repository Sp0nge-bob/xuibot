from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from loguru import logger

from config.client_downloads import get_client_catalog, get_platform_download
from config.payments import get_payment_method_by_key
from db import payment_methods as pay_methods_db
from config.plans import get_plan
from config.settings import settings
from config.trial import is_trial_email
from db import database as db
from db import promo_codes as promo_db
from db import promo_pending as pending_db
from db import trial_grants as trial_db
from db import bot_settings as settings_db
from db import tickets as tickets_db
from .telegram_html import safe_html_fragment
from ui.theme import screen
from services import platega_simulator as platega_sim
from services.payment_pending import (
    expires_in_from_order_created,
    fetch_pending_expires_in,
    get_resumable_pending_order,
    is_payment_window_expired,
)
from services.platega_client import (
    build_create_request,
    create_transaction,
    format_create_error_message,
    format_request_preview,
    get_return_urls,
    parse_create_response,
    PlategaAPIError,
)
from services.payment_flow import (
    PendingTestOutcome,
    apply_pending_test_outcome,
    check_payment_status,
)
from services.payment_processor import handle_platega_status
from services.pricing import get_plan_quote, list_plans, quote_from_order, quotes_for_plans
from services.subscription_labels import normalize_display_name, subscription_display_name
from services.subscription_sync import get_active_subscriptions_for_ui
from services.promo_redeem import redeem_promo_code
from services.test_mode import is_test_mode
from services.trial import claim_trial, get_trial_button_visible
from services.xui import build_plain_sub_link, build_sub_link
from .fulfillment_delivery import deliver_fulfillment
from .ui_helpers import safe_cb_answer, send_or_edit, user_answer, user_cb_message_answer
from .keyboards import (
    main_menu_kb,
    purchase_hub_kb,
    back_to_purchase_hub_kb,
    referral_program_kb,
    plans_kb,
    payment_methods_kb,
    test_scenario_kb,
    payment_kb,
    subscription_manage_kb,
    sub_link_client_picker_kb,
    sub_link_result_kb,
    no_subscription_kb,
    back_to_main_kb,
    fulfillment_success_kb,
    payment_failed_kb,
    trial_confirm_kb,
    extend_sub_picker_kb,
    purchase_action_kb,
    sub_name_prompt_kb,
    grant_promo_choice_kb,
    grant_promo_extend_picker_kb,
    link_email_info_kb,
    cancel_email_link_kb,
    unlink_email_confirm_kb,
    download_client_choice_kb,
    download_platform_choice_kb,
    download_platform_links_kb,
)
from .messages import (
    EXTEND_BLOCKED_REFUND_PENDING_MSG,
    main_menu_text,
    purchase_hub_text,
    referral_program_text,
    referral_bind_applied_text,
    plans_menu_text,
    plan_card_text,
    payment_method_text,
    test_payment_text,
    test_scenario_result_text,
    subscription_manage_text,
    no_subscription_text,
    pending_payment_text,
    promo_enter_text,
    trial_offer_text,
    sub_name_prompt_text,
    sub_rename_prompt_text,
    extend_sub_picker_text,
    purchase_action_text,
    download_clients_menu_text,
    download_platform_menu_text,
    download_platform_links_text,
)
from .states import UserStates

router = Router()


async def _block_new_payment_cb(cb: CallbackQuery) -> bool:
    from services.bot_lockdown import get_new_payment_block_response

    block = await get_new_payment_block_response(cb.from_user.id)
    if not block:
        return False
    alert_text, message_text = block
    await safe_cb_answer(cb, alert_text, show_alert=True)
    await user_cb_message_answer(cb, message_text, reply_markup=back_to_main_kb())
    return True


async def _block_new_payment_msg(message: Message) -> bool:
    from services.bot_lockdown import get_new_payment_block_response

    block = await get_new_payment_block_response(message.from_user.id)
    if not block:
        return False
    _, message_text = block
    await user_answer(message, message_text, reply_markup=back_to_main_kb())
    return True


def _payment_failure_kb(order: dict, result) -> "InlineKeyboardMarkup":
    from aiogram.types import InlineKeyboardMarkup
    if result.amount_mismatch or order.get("status") == "failed":
        return payment_failed_kb(order["id"])
    return back_to_main_kb()


async def _checkout_quote(
    state: FSMContext,
    plan_id: str,
    tg_id: int,
) -> "PriceQuote | None":
    return await get_plan_quote(plan_id, tg_id=tg_id)


async def _clear_promo_input_state(state: FSMContext) -> None:
    await state.set_state(None)


async def _user_has_paid_subs(tg_id: int) -> bool:
    paid = await db.get_active_paid_subscriptions(tg_id)
    return bool(paid)


async def _resolve_extend_subscription_id(
    tg_id: int,
    state: FSMContext,
    *,
    subscription_id: int | None = None,
) -> int | None:
    if subscription_id:
        sub = await db.get_subscription_by_id(subscription_id)
        if sub and sub["tg_id"] == tg_id and sub.get("is_active"):
            if not is_trial_email(sub.get("client_email")):
                return subscription_id
        return None

    data = await state.get_data()
    stored = data.get("extend_subscription_id")
    if stored:
        sub = await db.get_subscription_by_id(int(stored))
        if sub and sub["tg_id"] == tg_id and sub.get("is_active"):
            if not is_trial_email(sub.get("client_email")):
                return int(stored)

    paid_subs = await db.get_active_paid_subscriptions(tg_id)
    if len(paid_subs) == 1:
        return paid_subs[0]["id"]
    return None


async def _show_extend_sub_picker(
    cb: CallbackQuery,
    paid_subs: list[dict],
    *,
    plan_id: str | None = None,
) -> None:
    await send_or_edit(
        cb,
        extend_sub_picker_text(paid_subs),
        extend_sub_picker_kb(paid_subs, plan_id=plan_id),
    )


def _message_command(text: str) -> str | None:
    raw = (text or "").strip().split()[0]
    if not raw.startswith("/"):
        return None
    return raw.split("@")[0].lower()


async def _show_main_menu(
    target: Message | CallbackQuery,
    *,
    edit: bool = False,
    state: FSMContext | None = None,
    prepend_text: str | None = None,
    cb_answered: bool = False,
):
    user = target.from_user
    if isinstance(target, CallbackQuery) and not cb_answered:
        await safe_cb_answer(target)

    user_row = await db.get_or_create_user(user.id, user.username, user.first_name)
    if not isinstance(user_row, dict) or "email" not in user_row:
        user_row = await db.get_user(user.id)
    user_email = (user_row.get("email") or "").strip() if user_row else None
    subs = await get_active_subscriptions_for_ui(user.id)
    trial_available = await get_trial_button_visible(user.id, active_subs=subs)
    pending_promo = None
    pending_expires = None
    pending = await pending_db.get_active_pending_discount(user.id)
    if pending:
        promo = await promo_db.get_promo_by_id(pending["promo_id"])
        if promo:
            pending_promo = promo
            pending_expires = pending["expires_at"]
    greeting_template = await settings_db.get_start_greeting()
    announcement = await settings_db.get_start_announcement()
    if announcement:
        announcement = safe_html_fragment(announcement)
    refund_pending = await tickets_db.get_approved_refunds_pending_chargeback(user.id)
    pending_order = await get_resumable_pending_order(user.id)
    test_mode = await is_test_mode()
    text = main_menu_text(
        user.first_name,
        user.username,
        subs,
        greeting_template=greeting_template,
        announcement=announcement,
        refund_pending_chargeback=bool(refund_pending),
        pending_discount_promo=pending_promo,
        pending_discount_expires_at=pending_expires,
        pending_payment_plan_name=pending_order.get("plan_name") if pending_order else None,
        test_mode=test_mode,
    )
    if prepend_text:
        text = f"{prepend_text}\n\n{text}"
    kb = main_menu_kb(
        trial_available=trial_available,
        pending_tx_id=pending_order.get("platega_tx_id") if pending_order else None,
        user_email=user_email,
    )

    if isinstance(target, CallbackQuery):
        if edit:
            await send_or_edit(target, text, kb)
        else:
            await user_answer(target.message, text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


async def _notify_admins(text: str):
    from bot import bot as tg_bot
    for admin_id in settings.BOT_ADMINS:
        try:
            await tg_bot.send_message(admin_id, text)
        except Exception as e:
            logger.error("Failed to notify admin {}: {}", admin_id, e)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    from bot.faq_view import dismiss_faq_view
    from bot.ticket_chat import clear_active_session
    from services.referral import (
        notify_referrer_friend_bound,
        parse_referral_start_arg,
        try_bind_referrer,
    )

    if message.from_user:
        clear_active_session(message.from_user.id)
    await dismiss_faq_view(message.bot, message.chat.id)
    await state.clear()
    notice_text = None
    if message.from_user and message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1:
            arg = parts[1].strip()
            if arg.startswith("link_"):
                link_token = arg[5:].strip()
                from services.website_client import link_telegram_token
                res = await link_telegram_token(
                    token=link_token,
                    tg_id=message.from_user.id,
                    username=message.from_user.username,
                    first_name=message.from_user.first_name,
                )
                if res.get("ok"):
                    email_val = res.get("email") or ""
                    from db.database import apply_email_link_bonus
                    bonus_days = await apply_email_link_bonus(message.from_user.id)
                    bonus_line = f"\n\n🎁 <b>Вам начислен бонус:</b> +{bonus_days} дн. ко всем подпискам!" if bonus_days > 0 else ""
                    notice_text = (
                        f"✅ Аккаунт успешно привязан к email: <b>{email_val}</b>{bonus_line}\n\n"
                        f"Все ваши подписки с веб-сайта теперь доступны в Telegram-боте."
                    )
                else:
                    notice_text = f"❌ {res.get('detail', 'Не удалось привязать аккаунт.')}"
            else:
                referrer_id = parse_referral_start_arg(arg)
                if referrer_id:
                    bound = await try_bind_referrer(message.from_user.id, referrer_id)
                    if bound:
                        welcome = await _purchase_hub_referral_welcome(message.from_user.id)
                        notice_text = referral_bind_applied_text(welcome_eligible=welcome)
                        await notify_referrer_friend_bound(
                            referrer_id,
                            friend_first_name=message.from_user.first_name,
                            friend_username=message.from_user.username,
                        )
    await _show_main_menu(message, state=state, prepend_text=notice_text)


@router.message(Command("subscription"))
async def cmd_subscription(message: Message, state: FSMContext):
    await _clear_promo_input_state(state)
    from .tickets import show_subscriptions_manage

    await show_subscriptions_manage(message, message.from_user.id)


@router.callback_query(F.data == "promo_enter")
async def cb_promo_enter(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    await state.set_state(UserStates.waiting_promo_code)
    await state.update_data(promo_from_purchase=False, promo_from_extend=False)
    await safe_cb_answer(cb)
    await send_or_edit(cb, promo_enter_text(), back_to_main_kb())


@router.callback_query(F.data == "purchase_promo")
async def cb_purchase_promo(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    await state.set_state(UserStates.waiting_promo_code)
    await state.update_data(promo_from_purchase=True, promo_from_extend=False)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        promo_enter_text(from_purchase=True),
        back_to_purchase_hub_kb(),
    )


@router.callback_query(F.data == "extend_promo")
async def cb_extend_promo(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    data = await state.get_data()
    extend_sub_id = data.get("extend_subscription_id")
    back_cb = f"extend_sub:{extend_sub_id}" if extend_sub_id else "extend_menu"
    await state.set_state(UserStates.waiting_promo_code)
    await state.update_data(promo_from_purchase=True, promo_from_extend=True)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        promo_enter_text(from_purchase=True),
        back_to_purchase_hub_kb(back_callback=back_cb),
    )


@router.callback_query(F.data == "referral_program")
async def cb_referral_program(cb: CallbackQuery):
    from urllib.parse import quote

    from services.referral import build_referral_link, get_referral_dashboard

    await safe_cb_answer(cb)
    me = await cb.bot.get_me()
    link = build_referral_link(me.username or "", cb.from_user.id)
    dash = await get_referral_dashboard(cb.from_user.id)
    share_text = "Попробуй VPN — скидка на первую оплату по моей ссылке!"
    share_url = f"https://t.me/share/url?url={quote(link)}&text={quote(share_text)}"
    await send_or_edit(
        cb,
        referral_program_text(link=link, **dash),
        referral_program_kb(share_url),
    )


@router.callback_query(F.data == "main_menu")
async def cb_main_menu(cb: CallbackQuery, state: FSMContext):
    from bot.faq_view import dismiss_faq_view
    from bot.ticket_chat import clear_active_session

    await safe_cb_answer(cb)
    if cb.from_user:
        clear_active_session(cb.from_user.id)
    had_faq_view = await dismiss_faq_view(cb.bot, cb.message.chat.id)
    await _clear_promo_input_state(state)
    await _show_main_menu(cb, edit=not had_faq_view, state=state, cb_answered=True)


def _get_website_url() -> str:
    url = getattr(settings, "website_base_url", "")
    if not url:
        import urllib.parse
        target = (getattr(settings, "PUBLIC_WEBHOOK_URL", "") or "").strip()
        if target:
            if not target.startswith(("http://", "https://")):
                target = f"https://{target}"
            parts = urllib.parse.urlsplit(target)
            if parts.netloc:
                url = f"{parts.scheme}://{parts.netloc}"
    return url or "https://example.com"


@router.callback_query(F.data == "link_email_menu")
async def cb_link_email_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_cb_answer(cb)
    user_row = await db.get_user(cb.from_user.id)
    user_email = (user_row.get("email") or "").strip() if user_row else None
    site_url = _get_website_url()

    if user_email:
        import html
        safe_email = html.escape(user_email)
        text = screen(
            "✉️ Привязка почты",
            f"К вашему Telegram привязана почта:\n<b>{safe_email}</b>\n\n"
            f"🌐 <b>Личный кабинет на сайте:</b> <a href=\"{site_url}\">{site_url}</a>\n"
            "Все ваши подписки объединены с личным кабинетом. Вы можете входить на сайт по этой почте "
            "(через одноразовый код) и управлять своими VPN-ключами прямо из браузера в любое время.",
        )
    else:
        text = screen(
            "✉️ Привязка почты",
            "Почта ещё не привязана.\n\n"
            f"🌐 <b>Зачем привязывать почту?</b>\n"
            f"• <b>Личный кабинет на сайте:</b> на <a href=\"{site_url}\">{site_url}</a> вы сможете войти без Telegram по коду из письма.\n"
            "• <b>Резервный доступ:</b> если мессенджер временно недоступен или под рукой только браузер, все ваши подписки, QR-коды и продление всегда открыты на сайте.\n"
            "• <b>Единый доступ:</b> покупки в боте и на сайте объединяются в едином аккаунте.\n"
            "• <b>Бонусные дни:</b> за первую привязку начисляются бонусные дни ко всем вашим подпискам!",
        )
    await send_or_edit(cb, text, link_email_info_kb(user_email=user_email, website_url=site_url))


@router.callback_query(F.data == "start_link_email")
async def cb_start_link_email(cb: CallbackQuery, state: FSMContext):
    await safe_cb_answer(cb)
    await state.set_state(UserStates.waiting_email_input)
    site_url = _get_website_url()
    text = screen(
        "✉️ Привязка почты",
        "Введите ваш адрес электронной почты (например: <code>user@example.com</code>):\n\n"
        f"💡 <i>Почта свяжет ваш Telegram-аккаунт с сайтом <a href=\"{site_url}\">{site_url}</a>. "
        "Вы сможете просматривать и продлевать подписки прямо с сайта в любое время.</i>\n\n"
        "🔒 <i>Отправляя адрес электронной почты, вы даёте согласие на его обработку в соответствии с Политикой конфиденциальности проекта.</i>",
        hint="На этот адрес будет отправлен 6-значный одноразовый код для подтверждения.",
    )
    await send_or_edit(cb, text, cancel_email_link_kb())


@router.message(UserStates.waiting_email_input)
async def msg_email_input(message: Message, state: FSMContext):
    import html
    import re
    email = (message.text or "").strip().lower()
    if not re.match(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$", email):
        await message.answer(
            "❌ Некорректный формат email.\n\nПожалуйста, проверьте и введите корректный адрес:",
            reply_markup=cancel_email_link_kb(),
        )
        return

    wait_msg = await message.answer("⏳ Отправляем проверочный код на почту...")
    from services.website_client import request_otp_email
    res = await request_otp_email(tg_id=message.from_user.id, email=email)
    try:
        await wait_msg.delete()
    except Exception:
        pass

    if res.get("ok"):
        await state.update_data(link_email=email, otp_attempts=0)
        await state.set_state(UserStates.waiting_email_otp)
        text = screen(
            "✉️ Введите код из письма",
            f"Одноразовый проверочный код отправлен на <b>{html.escape(email)}</b>.\n\n"
            "💡 <i>Если письмо не пришло в течение 1–2 минут, обязательно проверьте папку «Спам».</i>",
            "Введите 6-значный код:",
        )
        await message.answer(text, reply_markup=cancel_email_link_kb())
    else:
        err_detail = html.escape(str(res.get("detail", "Не удалось отправить код подтверждения.")))
        await message.answer(
            f"❌ {err_detail}\n\nПопробуйте ввести другой адрес или нажмите отмену:",
            reply_markup=cancel_email_link_kb(),
        )


@router.message(UserStates.waiting_email_otp)
async def msg_email_otp_input(message: Message, state: FSMContext):
    import html
    code = (message.text or "").strip().replace(" ", "")
    data = await state.get_data()
    email = data.get("link_email")
    if not email:
        await state.clear()
        await _show_main_menu(message)
        return

    attempts = int(data.get("otp_attempts") or 0)
    if attempts >= 5:
        await state.clear()
        await message.answer(
            "❌ Превышено количество попыток ввода кода. Запросите новый код.",
            reply_markup=back_to_main_kb(),
        )
        return

    wait_msg = await message.answer("⏳ Проверяем код...")
    from services.website_client import verify_otp_email
    res = await verify_otp_email(tg_id=message.from_user.id, email=email, code=code)
    try:
        await wait_msg.delete()
    except Exception:
        pass

    if res.get("ok"):
        await state.clear()
        from db.database import apply_email_link_bonus
        bonus_days = await apply_email_link_bonus(message.from_user.id)
        bonus_line = f"\n\n🎁 <b>Вам начислен бонус:</b> +{bonus_days} дн. ко всем вашим подпискам!" if bonus_days > 0 else ""
        site_url = _get_website_url()
        text = screen(
            "✅ Почта успешно привязана!",
            f"Ваш аккаунт привязан к <b>{html.escape(email)}</b>.{bonus_line}\n\n"
            f"🌐 Теперь вы можете войти в личный кабинет на сайте:\n<a href=\"{site_url}\">{site_url}</a>\n"
            "Все ваши подписки и ключи автоматически объединены и доступны на сайте.",
        )
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        from bot.keyboards import BTN_HOME
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Открыть личный кабинет", url=site_url)],
            [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
        ])
        await message.answer(text, reply_markup=kb)

    else:
        attempts += 1
        err_detail = html.escape(str(res.get("detail", "Неверный проверочный код.")))
        if attempts >= 5:
            await state.clear()
            await message.answer(
                f"❌ {err_detail}\n\nПревышено количество попыток ввода кода. Запросите новый код.",
                reply_markup=back_to_main_kb(),
            )
            return
        await state.update_data(otp_attempts=attempts)
        await message.answer(
            f"❌ {err_detail}\n\nПопробуйте ввести код ещё раз или нажмите отмену:",
            reply_markup=cancel_email_link_kb(),
        )


@router.callback_query(F.data == "unlink_email_confirm")
async def cb_unlink_email_confirm(cb: CallbackQuery):
    await safe_cb_answer(cb)
    text = screen(
        "⚠️ Отвязка почты",
        "Вы уверены, что хотите отвязать почту от вашего Telegram-аккаунта?",
        hint="После отвязки подписки, купленные на сайте, останутся только на сайте. Подписки, оформленные в боте, останутся в боте.",
    )
    await send_or_edit(cb, text, unlink_email_confirm_kb())


@router.callback_query(F.data == "unlink_email_do")
async def cb_unlink_email_do(cb: CallbackQuery):
    await safe_cb_answer(cb)
    from services.website_client import unlink_email_account
    await unlink_email_account(cb.from_user.id)
    text = screen(
        "✅ Почта отвязана",
        "Почта успешно отвязана от Telegram.\n\n"
        "• Подписки бота сохранены в боте\n"
        "• Подписки сайта доступны только на сайте",
    )
    await send_or_edit(cb, text, back_to_main_kb())


@router.callback_query(F.data.startswith("resume_pay:"))
async def cb_resume_pay(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    tx_id = cb.data.split(":", 1)[1]
    order = await _guard_payment_order(cb, tx_id)
    if not order:
        return
    expires_in = await fetch_pending_expires_in(tx_id, order)
    if is_payment_window_expired(expires_in):
        await safe_cb_answer(
            cb,
            "Время оплаты истекло — выберите тариф заново",
            show_alert=True,
        )
        await _show_main_menu(cb, edit=True, state=state)
        return
    pending_text, pending_kb = await _pending_payment_view(order, tx_id)
    if not pending_text or not pending_kb:
        await safe_cb_answer(cb, "Не удалось восстановить оплату", show_alert=True)
        return
    await safe_cb_answer(cb)
    await send_or_edit(cb, pending_text, pending_kb)


@router.callback_query(F.data == "trial_offer")
async def cb_trial_offer(cb: CallbackQuery):
    ok, reason = await trial_db.can_claim_trial(cb.from_user.id)
    if not ok:
        await safe_cb_answer(cb, reason, show_alert=True)
        return
    await safe_cb_answer(cb)
    from services.limit_ip import get_trial_limit_ip

    limit_ip = await get_trial_limit_ip()
    await send_or_edit(cb, trial_offer_text(limit_ip=limit_ip), trial_confirm_kb())


@router.callback_query(F.data == "trial_confirm")
async def cb_trial_confirm(cb: CallbackQuery):
    await safe_cb_answer(cb, "Активируем пробный период…")
    await send_or_edit(cb, "⏳ Создаём пробную подписку…")
    try:
        result = await claim_trial(cb.from_user.id)
    except ValueError as e:
        await send_or_edit(cb, f"❌ {e}", back_to_main_kb())
        return
    except Exception as e:
        logger.exception("Trial claim error: {}", e)
        await send_or_edit(cb, "❌ Не удалось активировать пробный период. Попробуйте позже.", back_to_main_kb())
        return

    try:
        await cb.message.delete()
    except Exception:
        pass
    await deliver_fulfillment(
        cb.message.bot,
        cb.message.chat.id,
        text=result.text,
        photo=result.photo,
        link_message=result.link_message,
        setup_text=result.setup_text,
        setup_photos=result.setup_photos or None,
        reply_markup=fulfillment_success_kb(
            happ_url=result.happ_url,
            incy_url=getattr(result, "incy_url", None),
            sub_id=getattr(result, "subscription_id", None),
        ),
    )


async def _purchase_hub_referral_welcome(tg_id: int) -> bool:
    from db import referrals as ref_db

    flags = await ref_db.get_user_referral_flags(tg_id)
    if not flags["referred_by_tg_id"] or flags["referral_welcome_used"]:
        return False
    return await ref_db.count_paid_orders(tg_id) == 0


async def _show_tariffs_list(cb: CallbackQuery, state: FSMContext) -> None:
    if await _block_new_payment_cb(cb):
        return
    await _clear_promo_input_state(state)
    has_paid = await _user_has_paid_subs(cb.from_user.id)
    extend_blocked = await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id)
    welcome = await _purchase_hub_referral_welcome(cb.from_user.id)
    plans = await list_plans()
    quotes = await quotes_for_plans(plans, tg_id=cb.from_user.id)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        plans_menu_text(
            has_active_sub=has_paid and not extend_blocked,
            referral_welcome=welcome,
        ),
        plans_kb(plans, quotes=quotes),
    )


@router.callback_query(F.data == "tariffs")
async def cb_tariffs(cb: CallbackQuery, state: FSMContext):
    await _show_tariffs_list(cb, state)


@router.callback_query(F.data == "purchase_plans")
async def cb_purchase_plans(cb: CallbackQuery, state: FSMContext):
    await _show_tariffs_list(cb, state)


@router.callback_query(F.data.startswith("select_plan:"))
async def cb_select_plan(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    plan_id = cb.data.split(":", 1)[1]
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    if not quote:
        await safe_cb_answer(cb, "Тариф не найден", show_alert=True)
        return
    has_paid = await _user_has_paid_subs(cb.from_user.id)
    extend_blocked = await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id)
    await safe_cb_answer(cb)
    if has_paid:
        await send_or_edit(
            cb,
            purchase_action_text(quote.plan, quote=quote),
            purchase_action_kb(plan_id, can_extend=not extend_blocked),
        )
        return
    methods = await pay_methods_db.get_enabled_payment_methods()
    if not methods:
        await safe_cb_answer(cb, "Способы оплаты временно недоступны", show_alert=True)
        return
    await send_or_edit(
        cb,
        plan_card_text(quote.plan, quote=quote),
        payment_methods_kb(plan_id, methods=methods, quote=quote),
    )


@router.callback_query(F.data.startswith("purchase_new:"))
async def cb_purchase_new(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    plan_id = cb.data.split(":", 1)[1]
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    if not quote:
        await safe_cb_answer(cb, "Тариф не найден", show_alert=True)
        return
    methods = await pay_methods_db.get_enabled_payment_methods()
    if not methods:
        await safe_cb_answer(cb, "Способы оплаты временно недоступны", show_alert=True)
        return
    await state.update_data(extend_subscription_id=None)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        plan_card_text(quote.plan, quote=quote),
        payment_methods_kb(
            plan_id,
            methods=methods,
            quote=quote,
            back_callback=f"select_plan:{plan_id}",
        ),
    )


@router.callback_query(F.data.startswith("purchase_extend:"))
async def cb_purchase_extend(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    plan_id = cb.data.split(":", 1)[1]
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    if not quote:
        await safe_cb_answer(cb, "Тариф не найден", show_alert=True)
        return
    paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
    if not paid_subs:
        await safe_cb_answer(cb, "Нет активной подписки", show_alert=True)
        return
    if len(paid_subs) > 1:
        await safe_cb_answer(cb)
        await send_or_edit(
            cb,
            extend_sub_picker_text(paid_subs),
            extend_sub_picker_kb(paid_subs, plan_id=plan_id),
        )
        return
    sub_id = paid_subs[0]["id"]
    await state.update_data(extend_subscription_id=sub_id)
    methods = await pay_methods_db.get_enabled_payment_methods()
    if not methods:
        await safe_cb_answer(cb, "Способы оплаты временно недоступны", show_alert=True)
        return
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        plan_card_text(
            quote.plan,
            extend=True,
            quote=quote,
            extending_sub_name=subscription_display_name(paid_subs[0]),
        ),
        payment_methods_kb(
            plan_id,
            methods=methods,
            extend=True,
            quote=quote,
            back_callback=f"select_plan:{plan_id}",
            extend_sub_id=sub_id,
        ),
    )


@router.callback_query(F.data.regexp(r"^purchase_extend_sub:[^:]+:\d+$"))
async def cb_purchase_extend_sub(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    _, plan_id, sub_id_str = cb.data.split(":", 2)
    sub_id = int(sub_id_str)
    sub = await db.get_subscription_by_id(sub_id)
    if not sub or sub["tg_id"] != cb.from_user.id or not sub.get("is_active"):
        await safe_cb_answer(cb, "Подписка не найдена", show_alert=True)
        return
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    if not quote:
        await safe_cb_answer(cb, "Тариф не найден", show_alert=True)
        return
    methods = await pay_methods_db.get_enabled_payment_methods()
    if not methods:
        await safe_cb_answer(cb, "Способы оплаты временно недоступны", show_alert=True)
        return
    await state.update_data(extend_subscription_id=sub_id)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        plan_card_text(
            quote.plan,
            extend=True,
            quote=quote,
            extending_sub_name=subscription_display_name(sub),
        ),
        payment_methods_kb(
            plan_id,
            methods=methods,
            extend=True,
            quote=quote,
            back_callback=f"select_plan:{plan_id}",
            extend_sub_id=sub_id,
        ),
    )


@router.callback_query(F.data.startswith("extend_plan:"))
async def cb_extend_plan(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    plan_id = cb.data.split(":", 1)[1]
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    if not quote:
        await safe_cb_answer(cb, "Тариф не найден", show_alert=True)
        return

    sub_id = await _resolve_extend_subscription_id(cb.from_user.id, state)
    if not sub_id:
        paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
        if len(paid_subs) > 1:
            await safe_cb_answer(cb)
            await _show_extend_sub_picker(cb, paid_subs)
            return
        await safe_cb_answer(cb, "Выберите подписку для продления", show_alert=True)
        return

    sub = await db.get_subscription_by_id(sub_id)
    methods = await pay_methods_db.get_enabled_payment_methods()
    if not methods:
        await safe_cb_answer(cb, "Способы оплаты временно недоступны", show_alert=True)
        return
    await state.update_data(extend_subscription_id=sub_id)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        plan_card_text(
            quote.plan,
            extend=True,
            quote=quote,
            extending_sub_name=subscription_display_name(sub) if sub else None,
        ),
        payment_methods_kb(
            plan_id,
            methods=methods,
            extend=True,
            quote=quote,
            extend_sub_id=sub_id,
        ),
    )


@router.callback_query(F.data.startswith("pay:"))
async def cb_pay(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    _, plan_id, method_key = cb.data.split(":", 2)
    await _prompt_sub_display_name(cb, state, plan_id, method_key)


@router.callback_query(F.data.startswith("pay_extend:"))
async def cb_pay_extend(cb: CallbackQuery, state: FSMContext):
    if await _block_new_payment_cb(cb):
        return
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    parts = cb.data.split(":")
    plan_id = parts[1]
    method_key = parts[2]
    explicit_sub_id = int(parts[3]) if len(parts) > 3 else None
    subscription_id = await _resolve_extend_subscription_id(
        cb.from_user.id,
        state,
        subscription_id=explicit_sub_id,
    )
    if not subscription_id:
        paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
        if len(paid_subs) > 1:
            await safe_cb_answer(cb)
            await _show_extend_sub_picker(cb, paid_subs, plan_id=plan_id)
            return
        await safe_cb_answer(cb, "Выберите подписку для продления", show_alert=True)
        return
    await state.update_data(extend_subscription_id=subscription_id)
    await _start_payment(
        cb,
        plan_id,
        method_key,
        order_type="extend",
        state=state,
        subscription_id=subscription_id,
    )


async def _prompt_sub_display_name(
    cb: CallbackQuery,
    state: FSMContext,
    plan_id: str,
    method_key: str,
) -> None:
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    method = get_payment_method_by_key(method_key)
    if not quote or not method:
        await safe_cb_answer(cb, "Неверные данные оплаты", show_alert=True)
        return
    if not await pay_methods_db.is_payment_method_enabled(method_key):
        await safe_cb_answer(cb, "Этот способ оплаты отключён", show_alert=True)
        return

    default_name = await db.suggest_subscription_display_name(cb.from_user.id)
    await state.set_state(UserStates.waiting_sub_display_name)
    await state.update_data(
        pending_plan_id=plan_id,
        pending_method_key=method_key,
        pending_sub_display_name=default_name,
    )
    await safe_cb_answer(cb)
    await send_or_edit(cb, sub_name_prompt_text(default_name), sub_name_prompt_kb())


@router.callback_query(F.data == "sub_name_confirm")
async def cb_sub_name_confirm(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    plan_id = data.get("pending_plan_id")
    method_key = data.get("pending_method_key")
    display_name = data.get("pending_sub_display_name")
    if not plan_id or not method_key or not display_name:
        await safe_cb_answer(cb, "Сессия истекла", show_alert=True)
        await state.clear()
        return
    await state.set_state(None)
    await _start_payment(
        cb,
        plan_id,
        method_key,
        order_type="new",
        state=state,
        sub_display_name=display_name,
    )


@router.message(UserStates.waiting_sub_display_name)
async def msg_sub_display_name(message: Message, state: FSMContext):
    data = await state.get_data()
    plan_id = data.get("pending_plan_id")
    method_key = data.get("pending_method_key")
    if not plan_id or not method_key:
        await state.clear()
        await user_answer(message,"Сессия истекла.", reply_markup=back_to_main_kb())
        return

    name = normalize_display_name(message.text or "")
    if not name:
        await user_answer(message,
            "❌ Название: 1–32 символа, буквы, цифры и обычная пунктуация.",
            reply_markup=sub_name_prompt_kb(),
        )
        return

    await state.set_state(None)
    await state.update_data(pending_sub_display_name=name)
    if await _block_new_payment_msg(message):
        return
    await user_answer(message,"⏳ Создаём счёт на оплату...")
    await _start_payment_message(
        message,
        plan_id,
        method_key,
        order_type="new",
        state=state,
        sub_display_name=name,
    )


def _payment_metadata(user, plan_id: str, order_type: str) -> dict:
    user_name = user.username or user.first_name or str(user.id)
    return {
        "userId": str(user.id),
        "userName": user_name,
        "planId": plan_id,
        "orderType": order_type,
    }


def _payment_description(plan_name: str, *, extend: bool) -> str:
    action = "Продление" if extend else "Подписка"
    return f"{action}: {plan_name}"


async def _start_payment_message(
    message: Message,
    plan_id: str,
    method_key: str,
    *,
    order_type: str,
    state: FSMContext,
    subscription_id: int | None = None,
    sub_display_name: str | None = None,
) -> None:
    await _start_payment(
        message,
        plan_id,
        method_key,
        order_type=order_type,
        state=state,
        subscription_id=subscription_id,
        sub_display_name=sub_display_name,
        from_message=True,
    )


async def _start_payment(
    cb: CallbackQuery | Message,
    plan_id: str,
    method_key: str,
    *,
    order_type: str,
    state: FSMContext,
    subscription_id: int | None = None,
    sub_display_name: str | None = None,
    from_message: bool = False,
):
    if from_message:
        message = cb
        tg_id = message.from_user.id
        if await _block_new_payment_msg(message):
            return
    else:
        message = cb.message
        tg_id = cb.from_user.id
        if await _block_new_payment_cb(cb):
            return
    quote = await _checkout_quote(state, plan_id, tg_id)
    method = get_payment_method_by_key(method_key)
    if not quote or not method:
        if from_message:
            await user_answer(message,"Неверные данные оплаты", reply_markup=back_to_main_kb())
        else:
            await safe_cb_answer(cb, "Неверные данные оплаты", show_alert=True)
        return
    if not await pay_methods_db.is_payment_method_enabled(method_key):
        if from_message:
            await user_answer(message,"Этот способ оплаты отключён", reply_markup=back_to_main_kb())
        else:
            await safe_cb_answer(cb, "Этот способ оплаты отключён", show_alert=True)
        return

    plan = quote.plan
    extend = order_type == "extend"
    if extend:
        if await tickets_db.is_extend_blocked_by_pending_refund(tg_id):
            if from_message:
                await user_answer(message,EXTEND_BLOCKED_REFUND_PENDING_MSG, reply_markup=back_to_main_kb())
            else:
                await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
            return
        if not subscription_id:
            if from_message:
                await user_answer(message,"Выберите подписку для продления", reply_markup=back_to_main_kb())
            else:
                await safe_cb_answer(cb, "Выберите подписку для продления", show_alert=True)
            return

    if not from_message:
        await safe_cb_answer(cb)
    has_active_sub = await _user_has_paid_subs(tg_id) and not extend

    async def _payment_reply(text: str, kb=None) -> None:
        if from_message:
            await user_answer(message,text, reply_markup=kb)
        else:
            await send_or_edit(cb, text, kb)

    bot_username = (await message.bot.get_me()).username
    return_url, failed_url = get_return_urls(bot_username)
    payer = message.from_user if from_message else cb.from_user
    metadata = _payment_metadata(payer, plan_id, order_type)
    description = _payment_description(plan["name"], extend=extend)
    payload = f"tg:{tg_id}:{plan_id}:{order_type}"
    req = build_create_request(
        quote.final_price,
        description=description,
        return_url=return_url,
        failed_url=failed_url,
        payload=payload,
        metadata=metadata,
        payment_method=method["platega_id"],
    )
    preview = format_request_preview(req["path"], req["body"])

    if await is_test_mode():
        await _payment_reply(
            test_payment_text(
                plan, method["name"], method["emoji"],
                extend=extend, has_active_sub=has_active_sub, quote=quote,
                request_preview=preview,
            ),
            test_scenario_kb(
                plan_id,
                method_key,
                extend=extend,
                extend_sub_id=subscription_id if extend else None,
            ),
        )
        return

    if not from_message:
        await _payment_reply("⏳ Создаём счёт на оплату...")
    try:
        tx = await create_transaction(
            amount=quote.final_price,
            description=description,
            return_url=return_url,
            failed_url=failed_url,
            payload=payload,
            metadata=metadata,
            payment_method=method["platega_id"],
        )
    except PlategaAPIError as e:
        logger.exception("Platega error: {}", e)
        await _payment_reply(format_create_error_message(e), back_to_main_kb())
        return
    except Exception as e:
        logger.exception("Platega error: {}", e)
        await _payment_reply(format_create_error_message(e), back_to_main_kb())
        return

    parsed = parse_create_response(tx)
    tx_id = parsed["tx_id"]
    redirect = parsed["redirect"]
    if not tx_id or not redirect:
        await _payment_reply(
            "❌ Не удалось получить ссылку на оплату.",
            back_to_main_kb(),
        )
        return

    await db.create_order(
        tg_id=tg_id,
        plan_id=plan_id,
        plan_name=plan["name"],
        amount=quote.final_price,
        platega_tx_id=tx_id,
        payment_method=method_key,
        order_type=order_type,
        promo_code=quote.promo_code,
        original_amount=quote.base_price,
        discount_amount=quote.discount_amount,
        payment_redirect=redirect,
        subscription_id=subscription_id,
        sub_display_name=sub_display_name,
    )
    order = await db.get_order_by_platega_tx(tx_id) or {
        "created_at": None,
        "payment_redirect": redirect,
    }
    expires_in = parsed.get("expires_in") or expires_in_from_order_created(order.get("created_at"))

    await _payment_reply(
        pending_payment_text(
            plan, method["name"],
            extend=extend, has_active_sub=has_active_sub, quote=quote,
            expires_in=expires_in,
        ),
        payment_kb(redirect, tx_id),
    )


@router.callback_query(F.data.startswith("test_scenario:"))
async def cb_test_scenario(cb: CallbackQuery, state: FSMContext):
    if not await is_test_mode():
        await safe_cb_answer(cb, "Доступно только в тестовом режиме", show_alert=True)
        return
    if await _block_new_payment_cb(cb):
        return
    parts = cb.data.split(":")
    plan_id = parts[1]
    method_key = parts[2]
    scenario = parts[3]
    ext_flag = parts[4]
    explicit_sub_id = int(parts[5]) if len(parts) > 5 and parts[4] == "1" else None
    order_type = "extend" if ext_flag == "1" else "new"
    subscription_id = None
    if order_type == "extend":
        if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
            await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
            return
        subscription_id = await _resolve_extend_subscription_id(
            cb.from_user.id,
            state,
            subscription_id=explicit_sub_id,
        )
        if not subscription_id:
            paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
            if len(paid_subs) > 1:
                await safe_cb_answer(cb)
                await _show_extend_sub_picker(cb, paid_subs, plan_id=plan_id)
                return
            await safe_cb_answer(cb, "Выберите подписку для продления", show_alert=True)
            return
        await state.update_data(extend_subscription_id=subscription_id)
    await _apply_test_scenario(
        cb,
        plan_id,
        method_key,
        scenario,
        order_type=order_type,
        state=state,
        subscription_id=subscription_id,
    )


async def _apply_test_scenario(
    cb: CallbackQuery,
    plan_id: str,
    method_key: str,
    scenario: str,
    *,
    order_type: str,
    state: FSMContext,
    subscription_id: int | None = None,
):
    quote = await _checkout_quote(state, plan_id, cb.from_user.id)
    method = get_payment_method_by_key(method_key)
    if not quote or not method:
        await safe_cb_answer(cb, "Неверные данные", show_alert=True)
        return
    if not await pay_methods_db.is_payment_method_enabled(method_key):
        await safe_cb_answer(cb, "Этот способ оплаты отключён", show_alert=True)
        return

    plan = quote.plan
    extend = order_type == "extend"
    if extend:
        if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
            await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
            return
    has_active_sub = await _user_has_paid_subs(cb.from_user.id) and not extend
    data = await state.get_data()
    if extend and not subscription_id:
        subscription_id = await _resolve_extend_subscription_id(cb.from_user.id, state)
    sub_display_name = None if extend else data.get("pending_sub_display_name")

    if scenario == platega_sim.SCENARIO_CREATE_ERROR:
        await safe_cb_answer(cb)
        await send_or_edit(
            cb,
            test_scenario_result_text(scenario)
            + "\n\n"
            + format_create_error_message(
                PlategaAPIError("Unauthorized", status_code=401, detail="Invalid credentials")
            ),
            back_to_main_kb(),
        )
        return

    scenario_labels = {
        "CONFIRMED": "Симулируем оплату…",
        "CANCELED": "Симулируем отмену…",
        "PENDING": "Симулируем ожидание…",
        "CHARGEBACKED": "Симулируем возврат…",
        "CREATE_ERROR": "Симулируем ошибку…",
    }
    await safe_cb_answer(cb, scenario_labels.get(scenario, "Симулируем…"))
    bot_username = (await cb.bot.get_me()).username
    return_url, failed_url = get_return_urls(bot_username)
    metadata = _payment_metadata(cb.from_user, plan_id, order_type)
    description = _payment_description(plan["name"], extend=extend)
    payload = f"tg:{cb.from_user.id}:{plan_id}:{order_type}"

    try:
        tx = await create_transaction(
            amount=quote.final_price,
            description=description,
            return_url=return_url,
            failed_url=failed_url,
            payload=payload,
            metadata=metadata,
            payment_method=method["platega_id"],
        )
    except Exception as e:
        logger.exception("Test create error: {}", e)
        await send_or_edit(cb, format_create_error_message(e), back_to_main_kb())
        return

    parsed = parse_create_response(tx)
    tx_id = parsed["tx_id"]
    redirect = parsed["redirect"]
    if not tx_id:
        await send_or_edit(cb, "❌ Симулятор не вернул transactionId.", back_to_main_kb())
        return

    if scenario == platega_sim.SCENARIO_PENDING:
        platega_sim.set_scenario(tx_id, scenario, check_status=platega_sim.SCENARIO_PENDING)
    elif scenario == platega_sim.SCENARIO_CONFIRMED:
        platega_sim.set_scenario(tx_id, scenario, check_status=platega_sim.SCENARIO_CONFIRMED)
    elif scenario == platega_sim.SCENARIO_CANCELED:
        platega_sim.set_scenario(tx_id, scenario, check_status=platega_sim.SCENARIO_CANCELED)
    elif scenario == platega_sim.SCENARIO_CHARGEBACKED:
        platega_sim.set_scenario(tx_id, platega_sim.SCENARIO_CONFIRMED, check_status=platega_sim.SCENARIO_CHARGEBACKED)
    else:
        platega_sim.set_scenario(tx_id, scenario)

    await db.create_order(
        tg_id=cb.from_user.id,
        plan_id=plan_id,
        plan_name=plan["name"],
        amount=quote.final_price,
        platega_tx_id=tx_id,
        payment_method=method_key,
        order_type=order_type,
        promo_code=quote.promo_code,
        original_amount=quote.base_price,
        discount_amount=quote.discount_amount,
        payment_redirect=redirect or "",
        subscription_id=subscription_id,
        sub_display_name=sub_display_name,
    )

    if scenario == platega_sim.SCENARIO_PENDING:
        await send_or_edit(
            cb,
            pending_payment_text(
                plan, method["name"],
                extend=extend, has_active_sub=has_active_sub, quote=quote,
                expires_in=parsed.get("expires_in"),
                test_mode=True,
            ),
            payment_kb(redirect or "https://pay.platega.test/", tx_id, test_mode=True),
        )
        return

    if scenario == platega_sim.SCENARIO_CHARGEBACKED:
        confirm_body = platega_sim.build_callback_payload(tx_id, platega_sim.SCENARIO_CONFIRMED)
        await handle_platega_status(
            tx_id,
            platega_sim.SCENARIO_CONFIRMED,
            source="test_chargeback_step1",
            callback_body=confirm_body,
            notify=False,
        )
        chargeback_body = platega_sim.build_callback_payload(tx_id, platega_sim.SCENARIO_CHARGEBACKED)
        chargeback_result = await handle_platega_status(
            tx_id,
            platega_sim.SCENARIO_CHARGEBACKED,
            source="test_chargeback",
            callback_body=chargeback_body,
            notify=True,
        )
        text = chargeback_result.user_message or test_scenario_result_text(scenario, tx_id)
        failed_order = await db.get_order_by_platega_tx(tx_id) or order
        await send_or_edit(cb, text, _payment_failure_kb(failed_order, chargeback_result))
        return

    callback_body = platega_sim.build_callback_payload(tx_id, scenario)
    result = await handle_platega_status(
        tx_id,
        scenario,
        source="test_callback",
        callback_body=callback_body,
        notify=True,
    )

    if (result.subscription_id or result.happ_url or result.photo) and result.user_message:
        await cb.message.delete()
        await deliver_fulfillment(
            cb.message.bot,
            cb.message.chat.id,
            text=result.user_message,
            photo=result.photo,
            link_message=result.link_message,
            reply_markup=fulfillment_success_kb(
                happ_url=result.happ_url,
                incy_url=getattr(result, "incy_url", None),
                sub_id=result.subscription_id,
            ),
        )
        return

    text = result.user_message or test_scenario_result_text(scenario, tx_id)
    await send_or_edit(cb, text, back_to_main_kb())


PENDING_RECHECK_NOTE = "Оплата ещё не поступила — можно проверить снова или перейти к оплате"


async def _pending_payment_view(
    order: dict,
    tx_id: str,
    *,
    status_note: str | None = None,
    rechecked: bool = False,
):
    plan = get_plan(order["plan_id"])
    if not plan:
        return None, None
    method = get_payment_method_by_key(order.get("payment_method") or "")
    quote = quote_from_order(order, plan)
    extend = (order.get("order_type") or "new") == "extend"
    has_paid = await db.count_paid_subscriptions(order["tg_id"], active_only=True) > 0
    expires_in = await fetch_pending_expires_in(tx_id, order)
    redirect = (order.get("payment_redirect") or "").strip()
    test_mode = await is_test_mode()
    if not redirect and test_mode and tx_id.startswith("test-"):
        redirect = f"https://pay.platega.test/sim/{tx_id}"
    is_test = test_mode and tx_id.startswith("test-")
    note = status_note
    if rechecked and not note and not is_payment_window_expired(expires_in):
        note = PENDING_RECHECK_NOTE
    text = pending_payment_text(
        plan,
        method["name"] if method else "—",
        extend=extend,
        has_active_sub=has_paid and not extend,
        quote=quote,
        expires_in=expires_in,
        test_mode=is_test,
        status_note=note,
    )
    kb = payment_kb(redirect, tx_id, test_mode=is_test)
    return text, kb


async def _guard_payment_order(cb: CallbackQuery, tx_id: str) -> dict | None:
    order = await db.get_order_by_platega_tx(tx_id)
    if not order:
        await safe_cb_answer(cb, "Заказ не найден", show_alert=True)
        return None
    if order["tg_id"] != cb.from_user.id:
        await safe_cb_answer(cb, "Нет доступа к этому заказу", show_alert=True)
        return None
    if order["status"] == "paid":
        await safe_cb_answer(cb, "Оплата уже обработана!", show_alert=True)
        return None
    if order["status"] == "failed":
        await safe_cb_answer(cb, "Платёж отменён или истёк", show_alert=True)
        return None
    return order


async def _respond_payment_flow(cb: CallbackQuery, order: dict, tx_id: str, flow) -> None:
    result = flow.result
    status = flow.status

    if not result.handled and not result.user_message:
        await user_cb_message_answer(cb,"Не удалось обработать статус. Попробуйте позже.")
        return
    if result.already_paid:
        await user_cb_message_answer(cb,"Оплата уже обработана!", reply_markup=back_to_main_kb())
        return
    if result.amount_mismatch and result.user_message:
        await user_cb_message_answer(cb,
            result.user_message,
            reply_markup=_payment_failure_kb(order, result),
        )
        return
    if (result.subscription_id or result.happ_url or result.photo) and result.user_message:
        await deliver_fulfillment(
            cb.message.bot,
            cb.message.chat.id,
            text=result.user_message,
            photo=result.photo,
            link_message=result.link_message,
            reply_markup=fulfillment_success_kb(
                happ_url=result.happ_url,
                incy_url=getattr(result, "incy_url", None),
                sub_id=result.subscription_id,
            ),
        )
        return
    if status == "PENDING":
        pending_text, pending_kb = await _pending_payment_view(
            order,
            tx_id,
            rechecked=bool(result.user_message),
        )
        if pending_text and pending_kb:
            await send_or_edit(cb, pending_text, pending_kb)
            return
    if result.user_message:
        fresh_order = await db.get_order_by_platega_tx(tx_id) or order
        await user_cb_message_answer(cb,
            result.user_message,
            reply_markup=_payment_failure_kb(fresh_order, result),
        )
        return
    await user_cb_message_answer(cb,"Не удалось обработать статус. Попробуйте позже.")


async def _process_payment_check(
    cb: CallbackQuery,
    tx_id: str,
    *,
    simulate_success: bool,
    source: str,
) -> None:
    order = await _guard_payment_order(cb, tx_id)
    if not order:
        return

    if simulate_success:
        await safe_cb_answer(cb, "Симулируем оплату…")
    else:
        await safe_cb_answer(cb, "Проверяем…")

    try:
        flow = await check_payment_status(
            tx_id, simulate_confirm=simulate_success, source=source,
        )
    except Exception as e:
        logger.exception("Check payment error: {}", e)
        await user_cb_message_answer(cb,"Не удалось проверить оплату. Попробуйте позже.")
        return

    if simulate_success and not flow.result.handled and not flow.status:
        await safe_cb_answer(cb, "Счёт уже обработан", show_alert=True)
        return

    await _respond_payment_flow(cb, order, tx_id, flow)


async def _process_pending_test_outcome(cb: CallbackQuery, tx_id: str, outcome: PendingTestOutcome) -> None:
    if not await is_test_mode():
        await safe_cb_answer(cb, "Доступно только в тестовом режиме", show_alert=True)
        return

    order = await _guard_payment_order(cb, tx_id)
    if not order:
        return

    labels = {
        PendingTestOutcome.CHECK_STILL_PENDING: "Проверяем…",
        PendingTestOutcome.SIM_CONFIRM: "Симулируем оплату…",
        PendingTestOutcome.SIM_CANCEL: "Симулируем отмену…",
        PendingTestOutcome.SIM_EXPIRED: "Симулируем истечение…",
        PendingTestOutcome.WEBHOOK_CONFIRM: "Симулируем webhook…",
        PendingTestOutcome.WEBHOOK_MISMATCH: "Симулируем неверную сумму…",
    }
    await safe_cb_answer(cb, labels.get(outcome, "Обработка…"))

    try:
        flow = await apply_pending_test_outcome(tx_id, outcome)
    except (ValueError, KeyError) as e:
        await safe_cb_answer(cb, str(e), show_alert=True)
        return
    except Exception as e:
        logger.exception("Pending test outcome error: {}", e)
        await user_cb_message_answer(cb,"Ошибка симуляции. Попробуйте позже.")
        return

    if outcome == PendingTestOutcome.SIM_CONFIRM and not flow.result.handled and not flow.status:
        await safe_cb_answer(cb, "Счёт уже обработан", show_alert=True)
        return

    await _respond_payment_flow(cb, order, tx_id, flow)


@router.callback_query(F.data.startswith("check_pay:"))
async def cb_check_payment(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_payment_check(cb, tx_id, simulate_success=False, source="check_pay")


@router.callback_query(F.data.startswith("test_check_pay:"))
async def cb_test_check_payment(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.CHECK_STILL_PENDING)


@router.callback_query(F.data.startswith("test_sim_pay:"))
async def cb_test_sim_payment(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.SIM_CONFIRM)


@router.callback_query(F.data.startswith("test_sim_webhook:"))
async def cb_test_sim_webhook(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.WEBHOOK_CONFIRM)


@router.callback_query(F.data.startswith("test_sim_cancel:"))
async def cb_test_sim_cancel(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.SIM_CANCEL)


@router.callback_query(F.data.startswith("test_sim_expired:"))
async def cb_test_sim_expired(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.SIM_EXPIRED)


@router.callback_query(F.data.startswith("test_sim_mismatch:"))
async def cb_test_sim_mismatch(cb: CallbackQuery):
    tx_id = cb.data.split(":", 1)[1]
    await _process_pending_test_outcome(cb, tx_id, PendingTestOutcome.WEBHOOK_MISMATCH)


async def _show_subscriptions_manage(cb: CallbackQuery, tg_id: int) -> None:
    from .tickets import show_subscriptions_manage
    await show_subscriptions_manage(cb, tg_id)


@router.callback_query(F.data == "manage_sub")
async def cb_manage_sub(cb: CallbackQuery):
    await safe_cb_answer(cb)
    await _show_subscriptions_manage(cb, cb.from_user.id)


@router.callback_query(F.data == "extend_menu")
async def cb_extend_menu(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
    if not paid_subs:
        await safe_cb_answer(cb, "Нет активной подписки", show_alert=True)
        return
    if len(paid_subs) == 1:
        await state.update_data(extend_subscription_id=paid_subs[0]["id"])
        plans = await list_plans()
        quotes = await quotes_for_plans(plans, tg_id=cb.from_user.id)
        await safe_cb_answer(cb)
        await send_or_edit(
            cb,
            f"🔄 <b>Продление: {subscription_display_name(paid_subs[0])}</b>\n\n"
            "Выберите срок продления:",
            plans_kb(plans, extend=True, quotes=quotes),
        )
        return
    await safe_cb_answer(cb)
    await _show_extend_sub_picker(cb, paid_subs)


@router.callback_query(F.data.startswith("extend_sub:"))
async def cb_extend_sub(cb: CallbackQuery, state: FSMContext):
    await _clear_promo_input_state(state)
    if await tickets_db.is_extend_blocked_by_pending_refund(cb.from_user.id):
        await safe_cb_answer(cb, EXTEND_BLOCKED_REFUND_PENDING_MSG, show_alert=True)
        return
    sub_id = int(cb.data.split(":", 1)[1])
    sub = await db.get_subscription_by_id(sub_id)
    if not sub or sub["tg_id"] != cb.from_user.id or not sub.get("is_active"):
        await safe_cb_answer(cb, "Подписка не найдена", show_alert=True)
        return
    if is_trial_email(sub.get("client_email")):
        await safe_cb_answer(cb, "Пробную подписку нельзя продлить", show_alert=True)
        return
    await state.update_data(extend_subscription_id=sub_id)
    plans = await list_plans()
    quotes = await quotes_for_plans(plans, tg_id=cb.from_user.id)
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        f"🔄 <b>Продление: {subscription_display_name(sub)}</b>\n\nВыберите срок:",
        plans_kb(plans, extend=True, quotes=quotes),
    )


@router.callback_query(F.data.regexp(r"^manage_sub:\d+$"))
async def cb_manage_sub_detail(cb: CallbackQuery):
    sub_id = int(cb.data.split(":", 1)[1])
    from .tickets import show_subscription_detail
    await show_subscription_detail(cb, cb.from_user.id, sub_id)


@router.callback_query(F.data.startswith("sub_rename:"))
async def cb_sub_rename(cb: CallbackQuery, state: FSMContext):
    sub_id = int(cb.data.split(":", 1)[1])
    sub = await db.get_subscription_by_id(sub_id)
    if not sub or sub["tg_id"] != cb.from_user.id:
        await safe_cb_answer(cb, "Подписка не найдена", show_alert=True)
        return
    await state.set_state(UserStates.waiting_sub_rename)
    await state.update_data(rename_subscription_id=sub_id)
    await safe_cb_answer(cb)
    from aiogram.types import InlineKeyboardMarkup
    from .keyboards import nav_row
    await send_or_edit(
        cb,
        sub_rename_prompt_text(subscription_display_name(sub)),
        InlineKeyboardMarkup(inline_keyboard=[nav_row(f"manage_sub:{sub_id}")]),
    )


@router.message(UserStates.waiting_sub_rename)
async def msg_sub_rename(message: Message, state: FSMContext):
    data = await state.get_data()
    sub_id = data.get("rename_subscription_id")
    if not sub_id:
        await state.clear()
        await user_answer(message,"Сессия истекла.", reply_markup=back_to_main_kb())
        return

    name = normalize_display_name(message.text or "")
    if not name:
        await user_answer(message,"❌ Название: 1–32 символа, буквы, цифры и обычная пунктуация.")
        return

    sub = await db.get_subscription_by_id(int(sub_id))
    if not sub or sub["tg_id"] != message.from_user.id:
        await state.clear()
        await user_answer(message,"Подписка не найдена.", reply_markup=back_to_main_kb())
        return

    await db.update_subscription_display_name(int(sub_id), name)
    await state.clear()
    await user_answer(message,f"✅ Подписка переименована в <b>{name}</b>")
    from .tickets import show_subscription_detail
    await show_subscription_detail(message, message.from_user.id, int(sub_id))


def _promo_reply_kb(
    *,
    from_purchase: bool,
    from_extend: bool = False,
    extend_sub_id: int | None = None,
):
    if from_extend:
        back_cb = f"extend_sub:{extend_sub_id}" if extend_sub_id else "extend_menu"
        return back_to_purchase_hub_kb(back_callback=back_cb)
    if from_purchase:
        return back_to_purchase_hub_kb()
    return back_to_main_kb()


@router.message(UserStates.waiting_promo_code)
async def msg_promo_code(message: Message, state: FSMContext):
    data = await state.get_data()
    from_purchase = bool(data.get("promo_from_purchase"))
    from_extend = bool(data.get("promo_from_extend"))
    extend_sub_id = data.get("extend_subscription_id")
    promo_kb = _promo_reply_kb(
        from_purchase=from_purchase,
        from_extend=from_extend,
        extend_sub_id=int(extend_sub_id) if extend_sub_id else None,
    )

    cmd = _message_command(message.text or "")
    if cmd == "/admin":
        from bot.admin import cmd_admin
        await cmd_admin(message, state)
        return
    if cmd == "/start":
        await state.clear()
        await _show_main_menu(message, state=state)
        return
    if cmd == "/subscription":
        await _clear_promo_input_state(state)
        from .tickets import show_subscriptions_manage

        await show_subscriptions_manage(message, message.from_user.id)
        return
    if cmd == "/faq":
        await _clear_promo_input_state(state)
        from .faq import show_faq_menu_message

        await show_faq_menu_message(message)
        return
    if cmd:
        await _clear_promo_input_state(state)
        await user_answer(message,"Ввод промокода отменён.", reply_markup=promo_kb)
        return

    code = (message.text or "").strip()
    if not code:
        await user_answer(message,
            "Промокод не введён. Откройте «Покупка» → «Применить промокод» и попробуйте снова.",
            reply_markup=promo_kb,
        )
        return

    await user_answer(
        message,
        "⏳ Обрабатываем промокод…\n<i>Активация может занять несколько секунд.</i>",
    )
    try:
        result = await redeem_promo_code(message.from_user.id, code)
    except ValueError as e:
        await user_answer(message, f"❌ {e}", reply_markup=promo_kb)
        return
    except Exception as e:
        logger.exception("Promo redeem error: {}", e)
        await user_answer(message,
            "❌ Не удалось активировать промокод. Попробуйте позже.",
            reply_markup=promo_kb,
        )
        return
    await _clear_promo_input_state(state)

    if result.kind == "grant" and result.fulfillment:
        await deliver_fulfillment(
            message.bot,
            message.chat.id,
            text=result.fulfillment.text,
            photo=result.fulfillment.photo,
            link_message=result.fulfillment.link_message,
            reply_markup=fulfillment_success_kb(
                happ_url=getattr(result.fulfillment, "happ_url", None),
                incy_url=getattr(result.fulfillment, "incy_url", None),
                sub_id=getattr(result.fulfillment, "subscription_id", None),
            ),
        )
        return

    if result.kind == "grant_choice" and result.promo_id and result.message:
        await user_answer(message,
            result.message,
            reply_markup=grant_promo_choice_kb(result.promo_id),
        )
        return

    if result.message:
        await user_answer(
            message,
            result.message,
            reply_markup=promo_kb if from_purchase else back_to_main_kb(),
        )


async def _deliver_grant_fulfillment(cb: CallbackQuery, fulfillment) -> None:
    await deliver_fulfillment(
        cb.bot,
        cb.message.chat.id,
        text=fulfillment.text,
        photo=fulfillment.photo,
        link_message=fulfillment.link_message,
        reply_markup=fulfillment_success_kb(
            happ_url=getattr(fulfillment, "happ_url", None),
            incy_url=getattr(fulfillment, "incy_url", None),
            sub_id=getattr(fulfillment, "subscription_id", None),
        ),
    )


async def _run_grant_promo_cb(
    cb: CallbackQuery,
    *,
    promo_id: int,
    mode: str,
    subscription_id: int | None = None,
    loading_text: str = "⏳ Выдаём подписку по промокоду…",
) -> None:
    """Сразу отвечаем на callback, потом долгая выдача grant-промо."""
    from services.grant_promo import fulfill_grant_promo

    await safe_cb_answer(cb, "Выдаём…")
    try:
        await send_or_edit(cb, loading_text)
    except Exception:
        pass
    try:
        fulfillment = await fulfill_grant_promo(
            cb.from_user.id,
            promo_id,
            mode=mode,  # type: ignore[arg-type]
            subscription_id=subscription_id,
        )
    except ValueError as e:
        await send_or_edit(
            cb,
            f"❌ {e}",
            grant_promo_choice_kb(promo_id) if mode != "new" else back_to_main_kb(),
        )
        return
    except Exception as e:
        logger.exception("Grant promo {} failed: {}", mode, e)
        await send_or_edit(
            cb,
            "❌ Не удалось применить промокод. Попробуйте позже.",
            back_to_main_kb(),
        )
        return
    # Сразу убираем «Выдаём…», затем deliver
    try:
        await send_or_edit(cb, "✅ Промокод применён!\nОтправляю данные подписки…")
    except Exception:
        pass
    await _deliver_grant_fulfillment(cb, fulfillment)


async def _show_grant_promo_choice(cb: CallbackQuery, promo_id: int) -> None:
    from config.plans import get_plan
    from db import promo_codes as promo_db
    from services.grant_promo import grant_promo_choice_text

    promo = await promo_db.get_promo_by_id(promo_id)
    if not promo:
        await safe_cb_answer(cb, "Промокод не найден", show_alert=True)
        return
    plan = get_plan(promo_db.grant_plan_id(promo) or "")
    if not plan:
        await safe_cb_answer(cb, "Тариф промокода не настроен", show_alert=True)
        return
    paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
    if not paid_subs:
        await safe_cb_answer(cb, "Нет активной платной подписки", show_alert=True)
        return
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        grant_promo_choice_text(promo, plan, paid_subs),
        grant_promo_choice_kb(promo_id),
    )


@router.callback_query(F.data.regexp(r"^grant_promo:back:\d+$"))
async def cb_grant_promo_back(cb: CallbackQuery):
    promo_id = int(cb.data.rsplit(":", 1)[1])
    await _show_grant_promo_choice(cb, promo_id)


@router.callback_query(F.data.regexp(r"^grant_promo:extend:\d+$"))
async def cb_grant_promo_extend(cb: CallbackQuery):
    from services.grant_promo import grant_promo_extend_picker_text

    promo_id = int(cb.data.rsplit(":", 1)[1])
    paid_subs = await db.get_active_paid_subscriptions(cb.from_user.id)
    if not paid_subs:
        await safe_cb_answer(cb, "Нет активной платной подписки", show_alert=True)
        return
    if len(paid_subs) > 1:
        await safe_cb_answer(cb)
        await send_or_edit(
            cb,
            grant_promo_extend_picker_text(paid_subs),
            grant_promo_extend_picker_kb(promo_id, paid_subs),
        )
        return
    await _run_grant_promo_cb(
        cb,
        promo_id=promo_id,
        mode="extend",
        subscription_id=paid_subs[0]["id"],
        loading_text="⏳ Продлеваем подписку по промокоду…",
    )


@router.callback_query(F.data.regexp(r"^grant_promo:extend_sub:\d+:\d+$"))
async def cb_grant_promo_extend_sub(cb: CallbackQuery):
    parts = (cb.data or "").split(":")
    promo_id = int(parts[2])
    sub_id = int(parts[3])
    sub = await db.get_subscription_by_id(sub_id)
    if not sub or sub["tg_id"] != cb.from_user.id or not sub.get("is_active"):
        await safe_cb_answer(cb, "Подписка не найдена", show_alert=True)
        return
    await _run_grant_promo_cb(
        cb,
        promo_id=promo_id,
        mode="extend",
        subscription_id=sub_id,
        loading_text="⏳ Продлеваем подписку по промокоду…",
    )


@router.callback_query(F.data.regexp(r"^grant_promo:new:\d+$"))
async def cb_grant_promo_new(cb: CallbackQuery):
    promo_id = int(cb.data.rsplit(":", 1)[1])
    await _run_grant_promo_cb(
        cb,
        promo_id=promo_id,
        mode="new",
        loading_text="⏳ Выдаём новую подписку по промокоду…",
    )


@router.callback_query(F.data.startswith("sub_link:"))
async def cb_sub_link(cb: CallbackQuery):
    from aiogram.exceptions import TelegramBadRequest
    from .faq_view import dismiss_faq_view, set_faq_view_message_ids

    parts = (cb.data or "").split(":")
    sub_id = int(parts[1])
    client = parts[2] if len(parts) > 2 else None

    sub = await db.get_subscription_by_id(sub_id)
    if not sub or sub["tg_id"] != cb.from_user.id:
        await safe_cb_answer(cb, "Подписка не найдена", show_alert=True)
        return

    if not sub.get("is_active"):
        await safe_cb_answer(cb, "Подписка неактивна", show_alert=True)
        return

    if not sub.get("sub_id"):
        await safe_cb_answer(cb, "Ссылка недоступна", show_alert=True)
        return

    if cb.message:
        await dismiss_faq_view(cb.bot, cb.message.chat.id)

    disp_name = subscription_display_name(sub)
    if client not in ("happ", "incy"):
        from services.fulfillment_text import get_ios_happ_blocked_url

        await safe_cb_answer(cb)
        ios_url = get_ios_happ_blocked_url()
        if ios_url:
            clients_desc = (
                "📱 <b>Happ</b> — клиент с проверкой пинга (Android / ПК / iOS со "
                f'<a href="{ios_url}">сменой региона</a>)\n'
                "🛡 <b>INCY</b> — лёгкий клиент с простым интерфейсом (Android / ПК / iOS со "
                f'<a href="{ios_url}">сменой региона</a>)'
            )
        else:
            clients_desc = (
                "📱 <b>Happ</b> — клиент с проверкой пинга (Android / iOS / Windows / macOS)\n"
                "🛡 <b>INCY</b> — лёгкий клиент с простым интерфейсом (Android / iOS / Windows / macOS / Linux)"
            )
        prompt_text = screen(
            f"🔗 <b>QR и инструкция — {disp_name}</b>",
            f"Выберите приложение, для которого нужно показать QR-код и ключ подключения:\n\n{clients_desc}",
        )
        await send_or_edit(cb, prompt_text, sub_link_client_picker_kb(sub_id))
        return

    if client == "incy":
        from services.incy_crypto import encrypt_incy_crypt1

        plain_link = await build_plain_sub_link(sub["sub_id"])
        raw_name = (sub.get("display_name") or "").strip()
        custom_name = raw_name if raw_name and not raw_name.startswith("Web #") else None
        link = encrypt_incy_crypt1(plain_link, name=custom_name) if plain_link else None
        client_label = "INCY"
    else:
        link = await build_sub_link(sub["sub_id"])
        client_label = "Happ"

    if not link:
        await safe_cb_answer(cb, "Ссылка недоступна", show_alert=True)
        return

    from services.fulfillment import make_qr_photo_async
    from services.fulfillment_text import sub_link_standalone_message

    kind = "🎁 Пробная" if is_trial_email(sub.get("client_email")) else "✅ Платная"
    kb = sub_link_result_kb(sub_id, active_client=client)
    await safe_cb_answer(cb)

    try:
        photo = await make_qr_photo_async(link, f"vpn_link_{client}.png")
    except Exception as e:
        logger.warning("QR generation failed for {} (len={}): {}", client, len(link), e)
        photo = None

    if photo is None:
        fallback_text = (
            f"🔗 <b>{kind} подписка ({disp_name}) — {client_label}</b>\n\n"
            f"Скопируйте ключ подключения ниже 👇\n\n<code>{link}</code>"
        )
        await send_or_edit(cb, fallback_text, kb)
        return

    try:
        await cb.message.delete()
    except Exception:
        pass

    full_caption = (
        f"🔗 <b>{kind} подписка ({disp_name}) — {client_label}</b>\n\n"
        f"Отсканируйте QR или скопируйте ключ:\n<code>{link}</code>"
    )
    if len(full_caption) <= 950:
        try:
            await cb.message.answer_photo(
                photo,
                caption=full_caption,
                reply_markup=kb,
            )
            return
        except TelegramBadRequest as e:
            logger.warning("Single-message QR caption rejected ({}), falling back to 2 messages", e)
            photo = await make_qr_photo_async(link, f"vpn_link_{client}.png")

    photo_msg = await cb.message.answer_photo(
        photo,
        caption=f"🔗 <b>{kind} подписка ({disp_name}) — {client_label}</b>\n\nОтсканируйте QR или скопируйте ключ ниже 👇",
    )
    set_faq_view_message_ids(cb.message.chat.id, [photo_msg.message_id])
    followup = sub_link_standalone_message(link) or (
        f"🔗 <b>Скопируйте ссылку</b> (или отсканируйте QR выше):\n\n<code>{link}</code>"
    )
    await user_cb_message_answer(cb, followup, reply_markup=kb)


@router.callback_query(F.data.startswith("sub_info:"))
async def cb_sub_info(cb: CallbackQuery):
    parts = (cb.data or "").split(":")
    if len(parts) < 2:
        await safe_cb_answer(cb)
        return
    try:
        sub_id = int(parts[1])
    except ValueError:
        await safe_cb_answer(cb)
        return

    from .tickets import show_subscription_detail
    await show_subscription_detail(cb, cb.from_user.id, sub_id)


@router.callback_query(F.data == "dl_clients")
async def cb_download_clients(cb: CallbackQuery):
    from services.fulfillment_text import get_ios_happ_blocked_url

    await safe_cb_answer(cb)
    ios_url = get_ios_happ_blocked_url()
    await send_or_edit(
        cb,
        download_clients_menu_text(ios_guide_url=ios_url),
        download_client_choice_kb(),
    )


@router.callback_query(F.data.startswith("dl_app:"))
async def cb_download_app(cb: CallbackQuery):
    parts = (cb.data or "").split(":", 1)
    client_key = parts[1] if len(parts) == 2 else ""
    if get_client_catalog(client_key) is None:
        await safe_cb_answer(cb, "Приложение не найдено", show_alert=True)
        return
    await safe_cb_answer(cb)
    await send_or_edit(
        cb,
        download_platform_menu_text(client_key),
        download_platform_choice_kb(client_key),
    )


@router.callback_query(F.data.startswith("dl_plat:"))
async def cb_download_platform(cb: CallbackQuery):
    parts = (cb.data or "").split(":")
    if len(parts) != 3 or get_platform_download(parts[1], parts[2]) is None:
        await safe_cb_answer(cb, "Платформа не найдена", show_alert=True)
        return
    from services.fulfillment_text import get_ios_happ_blocked_url

    client_key, platform_key = parts[1], parts[2]
    await safe_cb_answer(cb)
    ios_url = get_ios_happ_blocked_url()
    await send_or_edit(
        cb,
        download_platform_links_text(client_key, platform_key, ios_guide_url=ios_url),
        download_platform_links_kb(client_key, platform_key, ios_guide_url=ios_url),
    )




