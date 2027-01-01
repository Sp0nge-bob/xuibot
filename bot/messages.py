"""Тексты интерфейса бота."""
import html
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from ui.theme import (
    brand_name,
    days_left,
    format_date,
    money,
    price_per_month,
    quote_block,
    renewal_hint,
    screen,
    traffic_label,
    user_chip,
)
from config.plans import Plan
from config.settings import settings
from config.trial import TRIAL_COOLDOWN_DAYS, TRIAL_DAYS, TRIAL_TRAFFIC_GB, is_trial_email
from services.pricing import PriceQuote
from services.client_network import ClientNetworkData
from services.subscription_labels import subscription_display_name, subscription_short_label


def _quote_discount_line(quote: PriceQuote, *, with_amount: bool = True) -> str:
    if quote.is_referral_discount:
        if with_amount:
            return f"👥 Реферальная скидка: <b>−{quote.discount_amount} ₽</b>"
        return "👥 Реферальная скидка"
    if quote.promo_code:
        if with_amount:
            return f"🎟 Промокод: <code>{quote.promo_code}</code> (−{quote.discount_amount} ₽)"
        return f"🎟 Промокод: <code>{quote.promo_code}</code>"
    if with_amount:
        return f"🎟 Скидка: <b>−{quote.discount_amount} ₽</b>"
    return "🎟 Скидка"


def _sub_kind_label(sub: Dict[str, Any]) -> str:
    if is_trial_email(sub.get("client_email")):
        return "🎁 <b>Пробная</b>"
    return f"📱 <b>{subscription_display_name(sub)}</b>"


def _sub_menu_line(sub: Dict[str, Any]) -> str:
    end = format_date(sub["end_date"])
    left = days_left(sub["end_date"])
    traffic = traffic_label(sub.get("traffic_limit_gb", 0))
    return f"{_sub_kind_label(sub)} · до <b>{end}</b> · {left} дн. · {traffic}"


def _promo_discount_label(promo: Dict[str, Any]) -> str:
    if promo.get("discount_type") == "percent":
        return f"{promo['discount_value']}%"
    return f"{promo['discount_value']} ₽"


def _pending_discount_menu_lines(promo: Dict[str, Any], expires_at: str) -> List[str]:
    try:
        expires = datetime.fromisoformat(expires_at.replace("Z", "")).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        expires = expires_at[:16]
    allowed = (promo.get("plan_ids") or "").strip()
    plans_hint = f"<code>{allowed}</code>" if allowed else "любой тариф"
    return [
        "🎟 <b>Активная скидка</b>",
        f"• Код: <code>{promo['code']}</code> · <b>−{_promo_discount_label(promo)}</b>",
        f"• Тарифы: {plans_hint}",
        f"• Действует до: <b>{expires} UTC</b>",
        "• Применится при оплате в «Покупка»",
    ]


def refund_pending_chargeback_notice() -> str:
    return quote_block(
        "💸 <b>Возврат средств в обработке</b>",
        "Ваша подписка находится в состоянии возврата средств. "
        "Она будет деактивирована, когда возврат подтвердится.",
    )


EXTEND_BLOCKED_REFUND_PENDING_MSG = (
    "Продление недоступно: ожидается подтверждение возврата средств от платёжной системы."
)


def main_menu_text(
    first_name: Optional[str],
    username: Optional[str],
    subscriptions: List[Dict[str, Any]],
    *,
    greeting_template: Optional[str] = None,
    announcement: Optional[str] = None,
    refund_pending_chargeback: bool = False,
    pending_discount_promo: Optional[Dict[str, Any]] = None,
    pending_discount_expires_at: Optional[str] = None,
    pending_payment_plan_name: Optional[str] = None,
    test_mode: bool = False,
) -> str:
    blocks: list[str] = [user_chip(first_name, username, template=greeting_template)]

    if announcement:
        blocks.append(announcement)

    if refund_pending_chargeback:
        blocks.append(refund_pending_chargeback_notice())

    if not subscriptions:
        blocks.append(quote_block(
            "📊 <b>Подписка:</b> пока нет активной.",
            "Можно начать с пробного периода или выбрать тариф.",
        ))
    elif len(subscriptions) == 1:
        blocks.append(quote_block(
            "📊 <b>Ваша подписка:</b>",
            _sub_menu_line(subscriptions[0]),
        ))
    else:
        lines = [_sub_menu_line(sub) for sub in subscriptions]
        blocks.append(quote_block(
            "📊 <b>Ваши подписки:</b>",
            *lines,
        ))

    if pending_discount_promo and pending_discount_expires_at:
        blocks.append(quote_block(*_pending_discount_menu_lines(
            pending_discount_promo, pending_discount_expires_at,
        )))

    if pending_payment_plan_name:
        blocks.append(quote_block(
            "⏳ <b>Незавершённая оплата</b>",
            f"Тариф: <b>{pending_payment_plan_name}</b> — нажмите «Вернуться к оплате»",
        ))

    footer = "⚠️ <i>Тестовый режим включён</i>" if test_mode else None
    return screen(
        f"🌐 <b>{brand_name()}</b>",
        *blocks,
        hint="Выберите действие ниже 👇",
        footer=footer,
    )


def help_hub_text() -> str:
    return screen(
        "💬 <b>Помощь и FAQ</b>",
        "Здесь собраны пошаговые инструкции по подключению, ответы на частые вопросы и связь с поддержкой.",
        hint="Выберите нужный раздел ниже 👇",
    )


def faq_menu_text(count: int) -> str:
    return screen(
        "❓ <b>FAQ</b>",
        f"Ответы на частые вопросы — <b>{count}</b> "
        f"{_ru_articles_word(count)}.",
        hint="Выберите тему ниже 👇",
    )


def faq_empty_text() -> str:
    return screen(
        "❓ <b>FAQ</b>",
        "Пока нет опубликованных статей.",
        hint="Загляните позже или напишите в поддержку.",
    )


def project_policy_text() -> str:
    return screen(
        "📄 <b>Документы</b>",
        "\n".join([
            f"Официальные документы сервиса <b>{brand_name()}</b>:",
            "",
            quote_block(
                "📄 <b>Политика конфиденциальности</b>",
                "Какие данные собираем, как храним и защищаем.",
                "",
                "📜 <b>Пользовательское соглашение</b>",
                "Правила использования сервиса и оформления подписки.",
                "",
                "💸 <b>Политика возврата</b>",
                "Условия и порядок рассмотрения обращений на возврат средств.",
            ),
        ]),
        hint="Нажмите кнопку ниже — документ откроется в браузере 👇",
    )


def _ru_articles_word(n: int) -> str:
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return "статей"
    last = n % 10
    if last == 1:
        return "статья"
    if 2 <= last <= 4:
        return "статьи"
    return "статей"


def referral_referrer_invited_text(
    *,
    friend_first_name: str | None,
    friend_username: str | None,
) -> str:
    from config.referral import REFERRAL_PAYMENT_BONUS_DAYS

    friend = user_chip(friend_first_name, friend_username)
    return screen(
        "👥 <b>Новый приглашённый</b>",
        f"По вашей ссылке зашёл: {friend}",
        f"После первой оплаты друга вы получите <b>+{REFERRAL_PAYMENT_BONUS_DAYS} дн.</b>",
        hint="Статистика — в разделе «Реферальная программа»",
    )


def referral_bind_applied_text(*, welcome_eligible: bool) -> str:
    if welcome_eligible:
        from config.referral import (
            REFERRAL_WELCOME_BONUS_DAYS,
            REFERRAL_WELCOME_DISCOUNT_PERCENT,
        )
        return screen(
            "👥 <b>Реферальная ссылка применена</b>",
            f"На первую оплату: <b>−{REFERRAL_WELCOME_DISCOUNT_PERCENT}%</b> "
            f"и <b>+{REFERRAL_WELCOME_BONUS_DAYS} дн.</b>",
        )
    return screen("👥 <b>Реферальная ссылка применена</b>")


def purchase_hub_text(*, referral_welcome: bool = False) -> str:
    extra = None
    if referral_welcome:
        from config.referral import (
            REFERRAL_WELCOME_BONUS_DAYS,
            REFERRAL_WELCOME_DISCOUNT_PERCENT,
        )
        extra = quote_block(
            f"🎁 По реферальной ссылке: <b>−{REFERRAL_WELCOME_DISCOUNT_PERCENT}%</b> "
            f"и <b>+{REFERRAL_WELCOME_BONUS_DAYS} дн.</b> на первую оплату."
        )
    return screen(
        "🛒 <b>Покупка</b>",
        "Сначала можно применить промокод или сразу выбрать тариф.",
        extra or "",
        hint="Выберите действие ниже 👇",
    )


def plans_menu_text(*, has_active_sub: bool = False, referral_welcome: bool = False) -> str:
    extra = ""
    if referral_welcome:
        from config.referral import (
            REFERRAL_WELCOME_BONUS_DAYS,
            REFERRAL_WELCOME_DISCOUNT_PERCENT,
        )
        extra = quote_block(
            f"🎁 По реферальной ссылке: <b>−{REFERRAL_WELCOME_DISCOUNT_PERCENT}%</b> "
            f"и <b>+{REFERRAL_WELCOME_BONUS_DAYS} дн.</b> на первую оплату."
        )
    hint = renewal_hint(has_active_sub=has_active_sub) or "Выберите подходящий план или примените промокод 👇"
    return screen(
        "📦 <b>Тарифы</b>",
        "Выберите подходящий план.",
        extra,
        hint=hint,
    )


def purchase_action_text(plan: Plan, quote: PriceQuote | None = None) -> str:
    return screen(
        f"📦 <b>{plan['name']}</b>",
        _price_block(quote, plan),
        hint="Продлить одну из ваших подписок или оформить новую?",
    )


def sub_name_prompt_text(default_name: str) -> str:
    return screen(
        "📱 <b>Название подписки</b>",
        "Как назвать новую подписку? Так будет проще отличать её в списке.",
        quote_block(f"По умолчанию: <b>{default_name}</b>"),
        hint="Отправьте своё название (до 32 символов) или нажмите «Продолжить».",
    )


def sub_rename_prompt_text(current_name: str) -> str:
    return screen(
        "✏️ <b>Переименование</b>",
        quote_block(f"Текущее название: <b>{current_name}</b>"),
        hint="Отправьте новое название (до 32 символов).",
    )


def extend_sub_picker_text(subs: List[Dict[str, Any]]) -> str:
    lines = [f"• {subscription_short_label(sub)}" for sub in subs]
    return screen(
        "🔄 <b>Продление подписки</b>",
        "Выберите, какую подписку продлить:",
        quote_block(*lines),
    )


def _price_block(quote: PriceQuote | None, plan: Plan) -> str:
    traffic = traffic_label(plan.get("traffic_gb", 0))
    ppm = price_per_month(plan)
    lines = [
        f"⏱ Срок: <b>{plan['days']} дн.</b>",
        f"📊 Трафик: {traffic}",
    ]
    if quote and quote.has_discount:
        lines += [
            f"💰 Цена: <s>{quote.base_price} ₽</s> → {money(quote.final_price)} · ~{ppm} ₽/мес",
            _quote_discount_line(quote),
        ]
    else:
        lines.append(f"💰 Цена: {money(plan['price'])} · ~{ppm} ₽/мес")
    return quote_block(*lines)


def plan_card_text(
    plan: Plan,
    *,
    extend: bool = False,
    has_active_sub: bool = False,
    quote: PriceQuote | None = None,
    extending_sub_name: str | None = None,
) -> str:
    is_renewal = extend or has_active_sub
    if extend and extending_sub_name:
        action = f"Продление: {extending_sub_name}"
    elif is_renewal:
        action = "Продление"
    else:
        action = "Тариф"
    hint_parts = [renewal_hint(extend=extend, has_active_sub=has_active_sub), "Выберите способ оплаты:"]
    hint = "\n".join(p for p in hint_parts if p) or None
    return screen(
        f"📦 <b>{action}: {plan['name']}</b>",
        _price_block(quote, plan),
        hint=hint,
    )


def payment_method_text(plan: Plan, method_name: str, method_emoji: str) -> str:
    return screen(
        "💳 <b>Оплата</b>",
        quote_block(
            f"📦 Тариф: <b>{plan['name']}</b> — {money(plan['price'])}",
            f"💰 Способ: {method_emoji} <b>{method_name}</b>",
        ),
        hint="Нажмите кнопку ниже — откроется страница оплаты.",
    )


def test_payment_text(
    plan: Plan,
    method_name: str,
    method_emoji: str,
    *,
    extend: bool = False,
    has_active_sub: bool = False,
    quote: PriceQuote | None = None,
    request_preview: str | None = None,
) -> str:
    is_renewal = extend or has_active_sub
    action = "Продление" if is_renewal else "Тариф"
    final_amount = quote.final_price if quote else plan["price"]
    if quote and quote.has_discount:
        summary = (
            f"📦 {action}: <b>{plan['name']}</b> — "
            f"<s>{quote.base_price}</s> {money(quote.final_price)}"
        )
    else:
        summary = f"📦 {action}: <b>{plan['name']}</b> — {money(plan['price'])}"
    blocks = [
        summary,
        f"💰 Способ: {method_emoji} <b>{method_name}</b>",
        f"💳 К оплате: {money(final_amount)}",
    ]
    if quote and quote.has_discount:
        blocks.append(_quote_discount_line(quote))
    renewal = renewal_hint(extend=extend, has_active_sub=has_active_sub)
    if renewal:
        blocks.append(renewal)
    if request_preview:
        blocks.append(
            "📡 <b>Запрос к Platega (не отправляется):</b>\n"
            f"{request_preview}\n\n"
            "📥 <b>Ожидаемый ответ:</b>\n"
            "<code>{\"transactionId\": \"...\", \"status\": \"PENDING\", \"redirect\": \"...\"}</code>"
        )
    return screen(
        "⚠️ <b>Тестовый режим</b>",
        *blocks,
        hint="Реальные деньги не списываются. Выберите сценарий:",
    )


def test_scenario_result_text(scenario: str, tx_id: str | None = None) -> str:
    labels = {
        "CONFIRMED": "✅ Оплачено",
        "CANCELED": "❌ Отмена",
        "PENDING": "⏳ Ожидание оплаты",
        "CHARGEBACKED": "↩️ Возврат средств",
        "CREATE_ERROR": "💥 Ошибка API",
    }
    label = labels.get(scenario, scenario)
    block = f"Сценарий: {label}"
    if tx_id:
        block += f"\n🆔 transactionId: <code>{tx_id}</code>"
    return screen("🧪 <b>Симуляция Platega</b>", block)


def _subscription_detail_block(
    sub: Dict[str, Any],
    sub_link: Optional[str] = None,
    *,
    limit_ip: int | None = None,
) -> str:
    from services.limit_ip import format_connections_limit_line

    end = format_date(sub["end_date"])
    left = days_left(sub["end_date"])
    traffic = traffic_label(sub.get("traffic_limit_gb", 0))
    lines = [
        f"📅 Действует до: <b>{end}</b> ({left} дн.)",
        f"📊 Трафик: {traffic}",
    ]
    if limit_ip is not None:
        lines.append(format_connections_limit_line(limit_ip))
    lines.append(f"👤 Клиент: <code>{sub['client_email']}</code>")
    return quote_block(*lines)


def subscription_manage_text(
    sub: Dict[str, Any],
    sub_link: Optional[str] = None,
    *,
    limit_ip: int | None = None,
) -> str:
    from services.fulfillment_text import get_ios_happ_blocked_url

    title = subscription_display_name(sub)
    blocks = [_subscription_detail_block(sub, sub_link, limit_ip=limit_ip)]
    ios_url = get_ios_happ_blocked_url()
    if ios_url:
        blocks.append(
            f'🍏 <i>На iPhone Happ недоступен в РФ App Store — '
            f'<a href="{ios_url}">инструкция по смене региона</a> '
            f'или используйте <b>INCY</b>.</i>'
        )
    return screen(
        f"⚙️ <b>{title}</b>",
        *blocks,
        hint="Что хотите сделать?",
    )


def subscriptions_picker_text(subs: List[Dict[str, Any]]) -> str:
    lines = [_sub_menu_line(sub) for sub in subs]
    return screen(
        "⚙️ <b>Подписки</b>",
        f"Активных: <b>{len(subs)}</b>",
        quote_block(*lines),
        hint="Выберите подписку или найдите её по названию 👇",
    )


def sub_email_search_prompt_text() -> str:
    return screen(
        "🔍 <b>Поиск подписки</b>",
        "Отправьте название подписки, например:",
        quote_block(
            "• <b>брат</b>",
            "• <b>мама</b>",
            "• <b>Подписка 3</b>",
        ),
        hint="Также можно ввести ID клиента (tg…).",
    )


def no_subscription_text() -> str:
    return screen(
        "⚙️ <b>Подписка</b>",
        "У вас пока нет активной подписки.",
        hint="Оформите тариф или возьмите пробный период в главном меню.",
    )


def trial_offer_text(*, limit_ip: int) -> str:
    from services.limit_ip import format_connections_limit_line

    return screen(
        "🎁 <b>Пробный период</b>",
        quote_block(
            f"⏱ Срок: <b>{TRIAL_DAYS} дн.</b>",
            f"📊 Трафик: <b>{TRIAL_TRAFFIC_GB} ГБ</b>",
            format_connections_limit_line(limit_ip),
            "👤 Клиент: <code>tgfree…</code>",
        ),
        f"Доступен <b>1 раз в {TRIAL_COOLDOWN_DAYS} дн.</b> на аккаунт Telegram.\n"
        "После окончания можно оформить платный тариф.",
        hint="Активировать пробный период?",
    )


def admin_trial_menu_text(grants: list) -> str:
    lines = [
        "🎁 <b>Пробные подписки</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        "Сброс снимает лимит 90 дней и удаляет активную пробную подписку с панели.",
        "",
    ]
    if not grants:
        lines.append("Выдач пробного периода пока не было.")
    else:
        lines.append("<b>Последние выдачи:</b>")
        for g in grants:
            label = g.get("username") or g.get("first_name") or str(g["tg_id"])
            date = str(g["granted_at"])[:10]
            lines.append(f"• {label} (<code>{g['tg_id']}</code>) — {date}")
    lines += ["", "Введите TG ID для сброса — кнопка ниже."]
    return "\n".join(lines)


def admin_trial_reset_all_confirm_text(*, trial_count: int, grants_count: int) -> str:
    return (
        "🗑 <b>Сброс всех пробных подписок</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Активных пробных подписок: <b>{trial_count}</b>\n"
        f"Записей о выдаче (лимит 90 дн.): <b>{grants_count}</b>\n\n"
        "Будет выполнено:\n"
        "• удаление tgfree* с панели на всех нодах\n"
        "• деактивация пробных подписок в БД\n"
        "• сброс лимита пробного периода для всех\n\n"
        "Продолжить?"
    )


def _truncate_preview(text: str, limit: int = 1200) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def admin_start_text_menu_text(
    greeting_preview: str,
    announcement: Optional[str],
    *,
    greeting_html_invalid: bool = False,
    announcement_html_invalid: bool = False,
    greeting_is_custom: bool = False,
) -> str:
    from ui.theme import DEFAULT_GREETING_TEMPLATE

    lines = [
        "📢 <b>Экран /start</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        "<b>👋 Приветствие</b>",
        "Шаблон с подстановкой имени пользователя.",
        "Плейсхолдеры: <code>{name}</code>, <code>{username}</code>, "
        "<code>{username_line}</code> (пробел + @ник, если есть).",
        "",
        "<b>Сейчас:</b>",
    ]
    if greeting_is_custom and greeting_html_invalid:
        lines.append(
            "⚠️ <i>Шаблон с ошибкой HTML — в меню показывается как обычный текст.</i>"
        )
    lines.append(_truncate_preview(greeting_preview, limit=400))
    if not greeting_is_custom:
        lines.append(
            f"<i>По умолчанию: <code>{DEFAULT_GREETING_TEMPLATE}</code></i>"
        )
    lines += [
        "",
        "<b>📰 Блок новостей</b>",
        "Произвольный текст между приветствием и статусом подписки.",
        "",
        "<b>Сейчас:</b>",
    ]
    if announcement:
        if announcement_html_invalid:
            lines.append(
                "⚠️ <i>Сохранённый текст с ошибкой HTML — в меню показывается как обычный текст.</i>"
            )
        lines.append(_truncate_preview(announcement))
    else:
        lines.append("<i>Не задано.</i>")
    lines += [
        "",
        "Статус подписки, промокод, тестовый режим и кнопки меню "
        "формируются ботом автоматически.",
    ]
    return "\n".join(lines)


def admin_start_greeting_edit_prompt_text() -> str:
    from ui.compliance import COMPLIANCE_HINT
    from ui.theme import DEFAULT_GREETING_TEMPLATE

    return (
        "✏️ <b>Шаблон приветствия</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Отправьте текст приветствия для главного меню.\n\n"
        "Подстановки:\n"
        "• <code>{name}</code> — имя из Telegram (или «друг»)\n"
        "• <code>{username}</code> — @ник без скобок\n"
        "• <code>{username_line}</code> — « (@ник)», если ник есть\n\n"
        f"Пример: <code>{DEFAULT_GREETING_TEMPLATE}</code>\n\n"
        f"<i>{COMPLIANCE_HINT}</i>\n\n"
        "Поддерживается HTML. Для отмены: /admin"
    )


def _legal_url_display(url: str, *, max_len: int = 64) -> str:
    u = (url or "").strip()
    if len(u) <= max_len:
        return u
    return u[: max_len - 1] + "…"


def admin_legal_menu_text(
    *,
    privacy_url: str,
    terms_url: str,
    refund_url: str = "",
    privacy_custom: bool,
    terms_custom: bool,
    refund_custom: bool = False,
) -> str:
    from config.legal import get_env_refund_policy_url

    resolved_refund_url = (refund_url or "").strip() or get_env_refund_policy_url()
    privacy_src = "админка / .env" if privacy_custom else ".env"
    terms_src = "админка / .env" if terms_custom else ".env"
    refund_src = "админка / .env" if refund_custom else ".env"
    return (
        "📄 <b>Юридические ссылки</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Кнопки в разделе «Документы» открывают эти URL.\n\n"
        f"🔒 <b>Политика конфиденциальности</b> ({privacy_src})\n"
        f"<code>{_legal_url_display(privacy_url)}</code>\n\n"
        f"📜 <b>Пользовательское соглашение</b> ({terms_src})\n"
        f"<code>{_legal_url_display(terms_url)}</code>\n\n"
        f"💸 <b>Политика возврата</b> ({refund_src})\n"
        f"<code>{_legal_url_display(resolved_refund_url)}</code>\n\n"
        "<i>Ссылка должна начинаться с https:// или http://</i>"
    )


def admin_legal_edit_prompt_text(*, kind: str, current: str) -> str:
    titles = {
        "privacy": "Политика конфиденциальности",
        "terms": "Пользовательское соглашение",
        "refund": "Политика возврата",
    }
    title = titles.get(kind, "Пользовательское соглашение")
    return (
        f"✏️ <b>{title}</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Отправьте новую ссылку (URL) на документ.\n\n"
        f"Сейчас:\n<code>{_legal_url_display(current, max_len=120)}</code>\n\n"
        "Для отмены: /admin"
    )


def admin_start_text_edit_prompt_text() -> str:
    from ui.compliance import COMPLIANCE_HINT

    return (
        "✏️ <b>Блок новостей /start</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Отправьте текст для блока новостей/акций.\n"
        "Поддерживается HTML: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, "
        "<code>&lt;code&gt;</code> и т.д.\n"
        "Каждый открытый тег нужно закрывать: <code>&lt;b&gt;текст&lt;/b&gt;</code>.\n\n"
        f"<i>{COMPLIANCE_HINT}</i>\n\n"
        "Для отмены: /admin"
    )


def admin_faq_menu_text(articles: list[dict]) -> str:
    published = sum(1 for a in articles if a.get("is_published"))
    lines = [
        "❓ <b>FAQ</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Всего статей: <b>{len(articles)}</b> · опубликовано: <b>{published}</b>",
        "",
        "Создавайте короткие статьи с заголовком, текстом и фото.",
        "Клиенты увидят их в разделе «FAQ» в главном меню.",
    ]
    if articles:
        lines.append("")
        lines.append("<b>Статьи:</b>")
        for a in articles[:12]:
            status = "✅" if a.get("is_published") else "⏸"
            title = (a.get("title") or "")[:48]
            lines.append(f"  {status} <code>#{a['id']}</code> {title}")
        if len(articles) > 12:
            lines.append(f"  … и ещё {len(articles) - 12}")
    return "\n".join(lines)


def admin_faq_detail_text(article: dict, *, photo_count: int) -> str:
    from db.faq import is_activation_faq_article

    status = "✅ Опубликована" if article.get("is_published") else "⏸ Скрыта"
    body = (article.get("body") or "").strip()
    preview = body[:400] + ("…" if len(body) > 400 else "") if body else "<i>Текст не задан</i>"
    lines = [
        f"❓ <b>FAQ #{article['id']}</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"<b>{article.get('title') or '—'}</b>",
    ]
    if is_activation_faq_article(article):
        lines.append(f"{status} · 🔒 системная · скриншоты Happ: <b>{photo_count}</b>")
    else:
        lines.append(f"{status} · фото: <b>{photo_count}</b>")
    lines += ["", preview]
    return "\n".join(lines)


def admin_faq_title_prompt_text() -> str:
    from ui.compliance import COMPLIANCE_HINT

    return (
        "✏️ <b>Заголовок FAQ</b>\n\n"
        "Короткое название для кнопки в списке (до 80 символов).\n\n"
        f"<i>{COMPLIANCE_HINT}</i>\n\n"
        "Отмена: /admin"
    )


def admin_faq_body_prompt_text(*, title: str) -> str:
    from ui.compliance import COMPLIANCE_HINT

    return (
        f"📝 <b>Текст статьи</b>\n"
        f"Заголовок: <b>{title}</b>\n\n"
        "Поддерживается HTML: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, "
        "<code>&lt;code&gt;</code> и т.д.\n\n"
        f"<i>{COMPLIANCE_HINT}</i>\n\n"
        "Отмена: /admin"
    )


def admin_faq_photos_prompt_text(*, count: int) -> str:
    return (
        "🖼 <b>Фото к статье</b>\n\n"
        f"Добавлено фото: <b>{count}</b> (макс. 10).\n"
        "Отправьте изображения сообщениями в чат.\n\n"
        "Когда закончите — нажмите «Готово» или «Пропустить»."
    )


def admin_faq_edit_title_prompt_text() -> str:
    return "✏️ <b>Новый заголовок</b>\n\nОтмена: /admin"


def admin_faq_edit_body_prompt_text() -> str:
    return (
        "📝 <b>Новый текст статьи</b>\n\n"
        "HTML как в Telegram. Отмена: /admin"
    )


def admin_debug_entry_confirm_text() -> str:
    return (
        "🧪 <b>Раздел отладки</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "⚠️ Здесь доступны опасные операции:\n"
        "• массовый сброс пробных подписок\n"
        "• очистка всех применений промокодов\n"
        "• сброс истории всех заказов\n"
        "• сброс учёта всех тикетов\n"
        "• сброс учёта пользователей\n\n"
        "Используйте только для отладки и тестирования.\n\n"
        "Войти в раздел?"
    )


def admin_limit_ip_text(*, trial_limit: int, paid_limit: int) -> str:
    from services.limit_ip import format_connections_limit_line

    return "\n".join([
        "📱 <b>Лимит одновременных подключений</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        "Параметр <code>limitIp</code> в 3x-ui — сколько уникальных IP могут "
        "одновременно пользоваться одной подпиской.",
        "",
        f"🎁 Пробная: {format_connections_limit_line(trial_limit)}",
        f"✅ Платная: {format_connections_limit_line(paid_limit)}",
        "",
        "<i>Новые клиенты получают лимит при выдаче. "
        "При сохранении здесь — обновление только на <b>основной</b> ноде; "
        "вторичные подтянет панель 3x-ui.</i>",
    ])


def admin_limit_ip_edit_prompt_text(*, kind: str, current: int) -> str:
    label = "пробной" if kind == "trial" else "платной"
    return (
        f"✏️ <b>Лимит {label} подписки</b>\n\n"
        f"Сейчас: <b>{current}</b>\n\n"
        "Отправьте целое число (0 — без лимита).\n"
        "Для отмены: /admin"
    )


def admin_happ_crypto_text(mode: str) -> str:
    from config.happ_crypto import HAPP_CRYPTO_MODE_LABELS, HAPP_CRYPTO_NONE

    label = HAPP_CRYPTO_MODE_LABELS.get(mode, mode)
    lines = [
        "🔐 <b>Шифрование ссылок Happ</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Текущий режим: <b>{label}</b>",
        "",
        "🔓 <b>Без шифрования</b> — обычная HTTPS-ссылка подписки.",
        "🔑 <b>Crypt3 RSA</b> — <code>happ://crypt3/…</code>, RSA-ключ из документации Happ.",
        "🌐 <b>Crypt5 (API)</b> — <code>happ://crypt5/…</code>, через crypto.happ.su.",
        "",
        "<i>RSA-ключ из docs Happ даёт префикс <code>happ://crypt3/</code>.</i>",
        "<i>Ссылки кэшируются в памяти; Crypt5 — после первого запроса к API без повторов.</i>",
    ]
    if mode != HAPP_CRYPTO_NONE:
        lines += [
            "",
            "Клиент не видит и не может переслать URL подписки.",
        ]
    return "\n".join(lines)


def admin_payment_methods_text(
    enabled: dict[str, bool],
    *,
    admin_notify_enabled: bool = True,
) -> str:
    from config.payments import all_payment_method_definitions

    notify_flag = "✅" if admin_notify_enabled else "❌"
    notify_status = "включены" if admin_notify_enabled else "выключены"
    lines = [
        "💳 <b>Способы оплаты</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"🔔 Уведомления об оплатах: {notify_flag} <b>{notify_status}</b>",
        "<i>Кто, сумма, тариф — всем из BOT_ADMINS.</i>",
        "",
        "Нажмите на способ, чтобы включить или отключить.",
        "Пользователи видят только <b>включённые</b> методы.",
        "",
    ]
    on_count = sum(1 for v in enabled.values() if v)
    for m in all_payment_method_definitions():
        flag = "✅" if enabled.get(m["key"]) else "❌"
        lines.append(
            f"{flag} {m['emoji']} <b>{m['name']}</b> "
            f"(Platega ID <code>{m['platega_id']}</code>)"
        )
    lines += [
        "",
        f"Включено: <b>{on_count}</b> из <b>{len(all_payment_method_definitions())}</b>",
        "",
        "<i>ID методов можно переопределить в .env (PLATEGA_*_METHOD).</i>",
        "<i>Доступность на стороне Platega уточняйте у менеджера.</i>",
    ]
    return "\n".join(lines)


def admin_hub_section_text(*, title: str, description: str) -> str:
    from ui.theme import screen

    return screen(title, description, hint="Выберите пункт ниже.")


def admin_backup_menu_text(
    *,
    backup_enabled: bool,
    interval: str,
    interval_label: str,
    local_retain: int,
    env_disabled: bool = False,
    admin_disabled: bool = False,
    interval_overridden: bool = False,
    env_interval: str | None = None,
    include_git: bool = False,
) -> str:
    if env_disabled:
        status = "⛔ <b>Отключён в .env</b> (<code>BACKUP_ENABLED=false</code>)"
    elif admin_disabled:
        status = "⏸ <b>Автобэкап выключен</b> (вручную в админке)"
    elif backup_enabled:
        status = (
            f"✅ <b>Автобэкап включён</b>\n"
            f"⏱ <b>{interval_label}</b> (<code>{interval}</code>)"
        )
    else:
        status = "⏸ <b>Автобэкап выключен</b>"

    interval_note = ""
    if not env_disabled and env_interval:
        if interval_overridden:
            interval_note = (
                f"\n<i>Интервал задан в админке (в .env: <code>{env_interval}</code>).</i>"
            )
        else:
            interval_note = (
                f"\n<i>Интервал из .env (<code>BACKUP_INTERVAL={env_interval}</code>).</i>"
            )

    git_label = "Включён" if include_git else "Исключён (по умолчанию)"

    return (
        "💾 <b>Бэкап</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"{status}{interval_note}\n\n"
        "Архив содержит:\n"
        "• <code>bot.db</code> — снимок SQLite\n"
        "• <code>nodes/*.db</code> — базы нод 3x-ui\n"
        "• <code>code/</code> + <code>.env</code> — код и окружение\n"
        f"• <code>.git</code> репозиторий: <b>{git_label}</b>\n"
        "• <code>manifest.json</code> — статистика\n"
        "• <code>restore.txt</code> — как восстановить\n"
        "• последние логи (если есть)\n\n"
        f"Локальные копии: <code>data/backups/</code> (хранится <b>{local_retain}</b>)\n"
        "Получатели: все ID из <code>BOT_ADMINS</code>.\n\n"
        "Выберите действие:"
    )


def admin_backup_interval_edit_prompt_text(
    *,
    interval: str,
    interval_label: str,
) -> str:
    return (
        "⏱ <b>Интервал автобэкапа</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Сейчас: <b>{interval_label}</b> (<code>{interval}</code>)\n\n"
        "Введите новый интервал:\n\n"
        "• <code>30m</code> — каждые 30 минут\n"
        "• <code>6h</code> — каждые 6 часов\n"
        "• <code>24h</code> — раз в сутки\n"
        "• <code>7d</code> — раз в 7 дней\n\n"
        "Допустимо от <b>30m</b> до <b>30d</b>.\n"
        "<i>Отмена — кнопка ниже.</i>"
    )


def admin_debug_menu_text(
    *,
    trial_count: int,
    promo_uses: int,
    promo_pending: int,
    orders_count: int = 0,
    tickets_count: int = 0,
    ticket_messages_count: int = 0,
    users_count: int = 0,
    test_mode: bool = False,
    test_mode_source: str = ".env",
    lockdown_summary: str = "выкл",
    lockdown_whitelist_count: int = 0,
) -> str:
    test_label = "вкл" if test_mode else "выкл"
    return (
        "🧪 <b>Отладка</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"🧪 TEST_MODE: <b>{test_label}</b> (<code>{test_mode_source}</code>)\n"
        f"🔒 Ограничение доступа: <b>{lockdown_summary}</b>"
        f" · белый список: <b>{lockdown_whitelist_count}</b>\n"
        f"🎁 Активных пробных подписок: <b>{trial_count}</b>\n"
        f"🎟 Применений промокодов (promo_uses): <b>{promo_uses}</b>\n"
        f"⏳ Ожидающих скидок (pending): <b>{promo_pending}</b>\n"
        f"🧾 Заказов в истории: <b>{orders_count}</b>\n"
        f"🎫 Тикетов: <b>{tickets_count}</b> · сообщений: <b>{ticket_messages_count}</b>\n"
        f"👥 Пользователей в БД: <b>{users_count}</b>\n\n"
        "📥 <b>Подтянуть с панели</b> — ★ Primary → БД "
        "(сроки после ручных правок в 3x-ui).\n"
        "🔍 <b>Диагностика панелей</b> — полный отчёт DNS/TCP/API "
        "(без ожидания падения нод).\n\n"
        "Выберите действие:"
    )


def admin_debug_panel_diag_running_text() -> str:
    return (
        "🔍 <b>Диагностика панелей</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Собираю health + DNS / TCP / HTTPS / API по всем нодам…\n"
        "Это может занять до ~1–2 мин. Отчёт придёт отдельными сообщениями."
    )


def admin_debug_pull_panel_confirm_text(*, active_subs: int) -> str:
    return (
        "📥 <b>Подтянуть данные с ★ Primary</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Активных подписок в БД: <b>{active_subs}</b>\n\n"
        "Бот прочитает клиентов на <b>основной</b> панели и запишет в БД:\n"
        "• <code>end_date</code> (срок)\n"
        "• <code>sub_id</code>, трафик\n"
        "• <code>is_active</code> (если на панели выкл / истёк — off в БД)\n\n"
        "⚠️ <b>Приоритет у панели</b> — даты в БД будут как в 3x-ui "
        "(в т.ч. укорочение). На панель <b>ничего не пишется</b>.\n\n"
        "Не путать с «Синхронизировать ноды» (там БД → панель)."
    )


def admin_debug_pull_panel_result_text(stats: dict) -> str:
    samples = stats.get("samples") or []
    sample_block = ""
    if samples:
        sample_block = "\n\n<b>Примеры:</b>\n" + "\n".join(
            f"• <code>{s}</code>" for s in samples[:8]
        )
    return (
        "📥 <b>Сверка с ★ Primary завершена</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Всего в прогоне: <b>{stats.get('total', 0)}</b>\n"
        f"Обновлено: <b>{stats.get('updated', 0)}</b>\n"
        f"Без изменений: <b>{stats.get('unchanged', 0)}</b>\n"
        f"Деактивировано: <b>{stats.get('deactivated', 0)}</b>"
        f" (нет/выкл/истекло на панели: <b>{stats.get('missing', 0)}</b>)\n"
        f"Ошибок: <b>{stats.get('failed', 0)}</b>"
        f"{sample_block}"
    )


def admin_debug_lockdown_menu_text(
    *,
    manual_enabled: bool,
    primary_ok: bool,
    pending_orders: int = 0,
    draining: bool = False,
    whitelist: list,
) -> str:
    if draining:
        status_block = (
            "⏳ <b>Ожидание завершения оплат</b>\n"
            f"PENDING-заказов: <b>{pending_orders}</b>\n\n"
            "• Новые тарифы и оплаты — заблокированы\n"
            "• Текущие платежи — дорабатываются\n"
            "• После нуля PENDING — полная блокировка"
        )
    elif manual_enabled and primary_ok:
        status_block = (
            "🔒 <b>Блокировка активна</b>\n\n"
            "Бот недоступен пользователям.\n"
            "Поддержка остаётся открытой.\n\n"
            "Без ограничений: админы и белый список."
        )
    elif manual_enabled:
        status_block = (
            "🔒 <b>Ручная блокировка включена</b>\n"
            "🔴 ★ Primary недоступна — действует автоблокировка."
        )
    elif not primary_ok:
        status_block = (
            "🔓 Ручная блокировка выключена\n"
            "🔴 ★ Primary недоступна — бот ограничен автоматически."
        )
    else:
        status_block = (
            "🔓 <b>Блокировка выключена</b>\n\n"
            "При включении с активными PENDING сначала дождётесь их завершения, "
            "затем включится полная блокировка."
        )

    primary_line = (
        "🟢 ★ Primary доступна"
        if primary_ok
        else "🔴 ★ Primary недоступна"
    )

    if whitelist:
        wl_lines = ["<b>Белый список:</b>"]
        for u in whitelist:
            label = u.get("username") or u.get("first_name") or str(u["tg_id"])
            if u.get("username") and not str(label).startswith("@"):
                label = f"@{u['username']}"
            wl_lines.append(f"• {label} · <code>{u['tg_id']}</code>")
        whitelist_block = "\n".join(wl_lines)
    else:
        whitelist_block = "Белый список пуст."

    return screen(
        "🔒 <b>Блокировка бота</b>",
        status_block,
        primary_line,
        whitelist_block,
        hint="Выберите действие:",
    )


def admin_debug_lockdown_add_prompt_text() -> str:
    return (
        "➕ <b>Добавить в белый список</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        "Отправьте TG ID пользователя, которому нужен доступ во время блокировки.\n"
        "Для отмены: кнопка «К блокировке»."
    )


def admin_debug_users_reset_confirm_text(*, users_count: int) -> str:
    return (
        "👥 <b>Сброс учёта пользователей</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Записей в <code>users</code>: <b>{users_count}</b>\n\n"
        "Будет выполнено:\n"
        "• удаление клиентов с панелей 3x-ui\n"
        "• деактивация всех активных подписок в БД\n"
        "• удаление всех записей из <code>users</code>\n"
        "• сброс лимитов пробного периода\n\n"
        "Заказы и тикеты не трогаются (сбросьте отдельно при необходимости).\n"
        "При следующем /start пользователи зарегистрируются заново.\n\n"
        "Продолжить?"
    )


def admin_debug_tickets_reset_confirm_text(
    *,
    tickets_count: int,
    messages_count: int,
) -> str:
    return (
        "🎫 <b>Сброс учёта тикетов</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Тикетов в БД: <b>{tickets_count}</b>\n"
        f"Сообщений в переписках: <b>{messages_count}</b>\n\n"
        "Будет выполнено:\n"
        "• удаление всех записей из <code>ticket_messages</code>\n"
        "• удаление всех записей из <code>tickets</code>\n\n"
        "Открытые и закрытые тикеты (возвраты, поддержка) будут удалены.\n"
        "Пользователи и подписки останутся.\n\n"
        "Продолжить?"
    )


def admin_debug_orders_reset_confirm_text(*, orders_count: int) -> str:
    return (
        "🧾 <b>Сброс истории заказов</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Заказов в БД: <b>{orders_count}</b>\n\n"
        "Будет выполнено:\n"
        "• удаление всех записей из <code>orders</code>\n"
        "• отвязка <code>order_id</code> у подписок и тикетов\n"
        "• очистка привязок промокодов к заказам\n\n"
        "Подписки и пользователи останутся.\n\n"
        "Продолжить?"
    )


def admin_debug_promo_reset_confirm_text(*, uses_count: int, pending_count: int) -> str:
    return (
        "🎟 <b>Очистка применений промокодов</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Записей promo_uses: <b>{uses_count}</b>\n"
        f"Ожидающих скидок: <b>{pending_count}</b>\n\n"
        "Будет выполнено:\n"
        "• удаление всех записей <code>promo_uses</code>\n"
        "• удаление всех ожидающих скидок (<code>promo_pending_discounts</code>)\n"
        "• обнуление <code>used_count</code> у всех промокодов\n\n"
        "Сами промокоды останутся без изменений.\n\n"
        "Продолжить?"
    )


def admin_trial_reset_confirm_text(
    tg_id: int,
    label: str,
    *,
    issued_at: str | None = None,
) -> str:
    issued_line = (issued_at or "—")[:16].replace("T", " ")
    return (
        "🔄 <b>Сброс пробного периода</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Пользователь: {label}\n"
        f"TG ID: <code>{tg_id}</code>\n"
        f"Выдана подписка: <b>{issued_line}</b>\n\n"
        "Будет удалена запись о выдаче пробного периода.\n"
        "Активная пробная подписка (tgfree) будет снята с панели.\n\n"
        "Продолжить?"
    )


def admin_debug_orders_menu_text(
    *,
    total_count: int,
    paid_count: int,
    pending_count: int,
    failed_count: int,
) -> str:
    return (
        "🧾 <b>Заказы</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Всего в БД: <b>{total_count}</b>\n"
        f"✅ Оплаченных: <b>{paid_count}</b>\n"
        f"⏳ Ожидают оплаты: <b>{pending_count}</b>\n"
        f"❌ Неуспешных: <b>{failed_count}</b>\n\n"
        "Просмотрите оплаты, ожидающие и неудачные заказы или сбросьте историю."
    )


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


_ORDER_LIST_TITLES = {
    "paid": "💳 <b>Оплаченные заказы</b>",
    "pending": "⏳ <b>Ожидают оплаты</b>",
    "failed": "❌ <b>Неудачные заказы</b>",
}


def _admin_order_user_label(order: Dict[str, Any]) -> str:
    username = (order.get("username") or "").strip()
    first_name = (order.get("first_name") or "").strip()
    tg_id = order.get("tg_id")
    if username:
        return f"@{html.escape(username)}"
    if first_name:
        return html.escape(first_name)
    return f"<code>{tg_id}</code>" if tg_id else "—"


def _admin_order_paid_at(order: Dict[str, Any]) -> str:
    raw = order.get("paid_at") or order.get("created_at") or ""
    if not raw:
        return "—"
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", ""))
        return dt.strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return str(raw)[:16].replace("T", " ")


def _admin_order_type_icon(order_type: str | None) -> str:
    return "🔄" if (order_type or "new") == "extend" else "🆕"


def _admin_order_type_label(order_type: str | None) -> str:
    return "Продление" if (order_type or "new") == "extend" else "Покупка"


def _admin_order_extras_line(order: Dict[str, Any]) -> str | None:
    promo = (order.get("promo_code") or "").strip()
    discount = _safe_int(order.get("discount_amount"))
    parts: list[str] = []
    if promo:
        parts.append(f"🎟 <code>{html.escape(promo)}</code>")
    elif discount > 0:
        parts.append(f"👥 −{discount} ₽")
    if str(order.get("platega_tx_id") or "").startswith("test-"):
        parts.append("🧪 тест")
    return " · ".join(parts) if parts else None


def _admin_order_list_card(order: Dict[str, Any]) -> str:
    status = (order.get("status") or "").strip()
    if status == "failed":
        status_mark = "❌"
    elif status == "pending":
        status_mark = "⏳"
    else:
        status_mark = _admin_order_type_icon(order.get("order_type"))
    action = _admin_order_type_label(order.get("order_type"))
    if status == "failed":
        action = f"{action} · не оплачен"
    elif status == "pending":
        action = f"{action} · ожидает"
    plan = html.escape(str(order.get("plan_name") or "—"))
    amount = _safe_int(order.get("amount"))
    # pending: paid_at пуст — показываем created
    when = _admin_order_paid_at(order)
    lines = [
        f"{status_mark} <b>#{order.get('id')}</b>  ·  {when}",
        f"📦 {plan}  ·  {money(amount)}  ·  <i>{action}</i>",
        f"👤 {_admin_order_user_label(order)}  ·  <code>{order.get('tg_id')}</code>",
    ]
    extras = _admin_order_extras_line(order)
    if extras:
        lines.append(extras)
    return "\n".join(lines)


def admin_order_button_label(order: Dict[str, Any]) -> str:
    order_id = int(order["id"])
    amount = _safe_int(order.get("amount"))
    status = (order.get("status") or "").strip()
    if status == "failed":
        icon = "❌"
    elif status == "pending":
        icon = "⏳"
    else:
        icon = _admin_order_type_icon(order.get("order_type"))
    paid = _admin_order_paid_at(order)[:10]
    plan = (order.get("plan_name") or "—")[:14]
    label = f"{icon} #{order_id} · {paid} · {amount} ₽ · {plan}"
    return label[:64]


def _admin_order_status_label(status: str | None) -> str:
    mapping = {
        "paid": "✅ оплачен",
        "pending": "⏳ ожидает",
        "failed": "❌ неуспешен",
    }
    return mapping.get((status or "").strip(), status or "—")


def admin_debug_orders_list_text(
    orders: list[Dict[str, Any]],
    *,
    status: str,
    page: int,
    total_count: int,
    page_size: int,
) -> str:
    from ui.theme import SEP

    title = _ORDER_LIST_TITLES.get(status, "🧾 <b>Заказы</b>")
    empty_hint = {
        "failed": "📭 <i>Неудачных заказов в БД пока нет.</i>",
        "pending": "📭 <i>Нет заказов, ожидающих оплаты.</i>",
        "paid": "📭 <i>Оплаченных заказов в БД пока нет.</i>",
    }.get(status, "📭 <i>Заказов нет.</i>")
    if total_count == 0:
        return screen(title, empty_hint)
    if not orders:
        return screen(
            title,
            "На этой странице записей нет.",
            hint="Вернитесь на предыдущую страницу",
        )

    start = page * page_size + 1
    end = start + len(orders) - 1
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    cards: list[str] = []
    for idx, order in enumerate(orders):
        if idx > 0:
            cards.append(SEP)
        cards.append(_admin_order_list_card(order))

    hint = {
        "failed": "Нажмите заказ ниже — можно написать клиенту",
        "pending": "Ожидают webhook/оплаты · нажмите для подробностей",
        "paid": "Нажмите заказ ниже, чтобы открыть подробности",
    }.get(status, "Нажмите заказ ниже, чтобы открыть подробности")
    return screen(
        title,
        (
            f"📄 Страница <b>{page + 1}</b> из <b>{total_pages}</b>  ·  "
            f"записи <b>{start}–{end}</b> из <b>{total_count}</b>"
        ),
        "\n".join(cards),
        hint=hint,
    )


def admin_debug_order_user_message_prompt_text(order: Dict[str, Any]) -> str:
    plan = html.escape(str(order.get("plan_name") or "—"))
    return screen(
        "💬 <b>Сообщение клиенту</b>",
        (
            f"Заказ <b>#{order.get('id')}</b> · {plan}\n"
            f"👤 {_admin_order_user_label(order)} · <code>{order.get('tg_id')}</code>"
        ),
        "Отправьте текст — он уйдёт пользователю с пометкой о неудачной оплате.\n"
        "Для отмены: кнопка «К заказу» или /admin",
    )


def _admin_order_subscription_lines(order: Dict[str, Any]) -> list[str]:
    sub_id = order.get("subscription_id")
    if not sub_id:
        return ["🔗 Подписка: <i>не привязана</i>"]
    email = html.escape(str(order.get("subscription_email") or "—"))
    active = order.get("subscription_active")
    state = "🟢 активна" if active else "⚪ неактивна"
    display = html.escape(
        str(order.get("subscription_display_name") or order.get("sub_display_name") or "—")
    )
    end_raw = order.get("subscription_end_date")
    end_s = "—"
    if end_raw:
        try:
            end_s = datetime.fromisoformat(str(end_raw).replace("Z", "")).strftime("%d.%m.%Y")
        except ValueError:
            end_s = str(end_raw)[:10]
    return [
        f"🔗 Подписка: <b>#{sub_id}</b> · <code>{email}</code> · {state}",
        f"📱 Название: <b>{display}</b> · до <b>{end_s}</b>",
    ]


def _admin_payment_method_line(order: Dict[str, Any]) -> str:
    method_key = (order.get("payment_method") or "").strip()
    if not method_key:
        return "—"
    from config.payments import get_payment_method_by_key

    method = get_payment_method_by_key(method_key)
    if method:
        return f"{method['emoji']} {method['name']}"
    return html.escape(method_key)


def _admin_referrer_suffix(order: Dict[str, Any]) -> str:
    """Подпись «от кого» для реферальной скидки."""
    rid = order.get("referrer_tg_id")
    if rid is None:
        return ""
    try:
        rid_i = int(rid)
    except (TypeError, ValueError):
        return ""
    un = (order.get("referrer_username") or "").strip().lstrip("@")
    fn = (order.get("referrer_first_name") or "").strip()
    if un:
        who = f"@{html.escape(un)}"
    elif fn:
        who = html.escape(fn)
    else:
        who = "пользователь"
    return f" · от {who} (<code>{rid_i}</code>)"


def _admin_discount_lines(order: Dict[str, Any]) -> list[str]:
    promo = (order.get("promo_code") or "").strip()
    discount = _safe_int(order.get("discount_amount"))
    original = _safe_int(order.get("original_amount"))
    amount = _safe_int(order.get("amount"))
    lines: list[str] = []
    if original and original != amount:
        lines.append(f"💵 Без скидки: <b>{original} ₽</b>")
    if promo:
        disc = f" (−{discount} ₽)" if discount > 0 else ""
        lines.append(f"🎟 Промокод: <code>{html.escape(promo)}</code>{disc}")
    elif discount > 0:
        lines.append(
            f"👥 Реферальная скидка: <b>−{discount} ₽</b>"
            f"{_admin_referrer_suffix(order)}"
        )
    else:
        lines.append("🏷 Скидка: <i>нет</i>")
    return lines


def admin_extend_pick_text(*, sub_id: int, end_date: str, client_email: str) -> str:
    end_s = (end_date or "")[:10] or "—"
    return (
        "⏰ <b>Продление подписки</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Подписка: <code>#{sub_id}</code>\n"
        f"Клиент: <code>{html.escape(str(client_email or '—'))}</code>\n"
        f"Сейчас до: <b>{end_s}</b>\n\n"
        "Выберите срок или введите своё число дней."
    )


def admin_extend_custom_prompt_text() -> str:
    return (
        "✏️ <b>Своё продление</b>\n\n"
        "Отправьте число дней одним сообщением (например <code>14</code>).\n"
        "Максимум: <b>3650</b>."
    )


def admin_rotate_link_confirm_text(
    *,
    sub_id: int,
    client_email: str,
    old_sub_id: str | None,
) -> str:
    current = html.escape(str(old_sub_id or "—"))
    return (
        "🔄 <b>Перегенерировать ссылку</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Подписка: <code>#{sub_id}</code>\n"
        f"Клиент: <code>{html.escape(str(client_email or '—'))}</code>\n"
        f"Текущий subId: <code>{current}</code>\n\n"
        "Будет выдан новый subId. Срок, трафик и сам клиент не меняются.\n"
        "Старая ссылка сразу перестанет работать.\n"
        "Клиент получит новую ссылку в боте."
    )


def admin_rotate_link_done_text(
    *,
    old_sub_id: str | None,
    new_sub_id: str,
    notified: bool,
) -> str:
    notify = "клиент уведомлён" if notified else "уведомление не доставлено"
    return (
        "✅ <b>Ссылка перегенерирована</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Было: <code>{html.escape(str(old_sub_id or '—'))}</code>\n"
        f"Стало: <code>{html.escape(new_sub_id)}</code>\n"
        f"<i>{notify}</i>"
    )


def admin_extend_done_text(*, days: int, new_end: str, notified: bool) -> str:
    end_s = (new_end or "")[:10] or "—"
    notify = "клиент уведомлён" if notified else "уведомление не доставлено"
    return (
        f"✅ Подписка продлена на <b>{days} дн.</b>\n"
        f"Новый срок: до <b>{end_s}</b>\n"
        f"<i>{notify}</i>"
    )


def admin_broadcast_prompt_text(*, user_count: int) -> str:
    return screen(
        "📢 <b>Объявление</b>",
        "Пришлите <b>одно сообщение</b> — его целиком получат все пользователи бота.",
        "Сохраняются текст, форматирование, фото, альбом, видео и файлы.",
        hint=f"Получателей в базе: {user_count}. /admin — отмена.",
    )


def admin_broadcast_confirm_text(*, parts: int, user_count: int) -> str:
    album = "альбом" if parts > 1 else "сообщение"
    return screen(
        "📢 <b>Превью объявления</b>",
        f"Так уйдёт {album} ({parts} сообщ.) <b>{user_count}</b> пользователям.",
        hint="Сообщение выше — как увидят клиенты. Не удаляйте исходное сообщение до конца рассылки.",
    )


def admin_broadcast_empty_users_text() -> str:
    return screen(
        "📢 <b>Объявление</b>",
        "В базе ещё нет пользователей для рассылки.",
        hint="Кнопка появится после первого /start клиента.",
    )


def admin_broadcast_progress_text(*, sent: int, failed: int, total: int) -> str:
    return (
        f"📢 Рассылка: <b>{sent}</b> из <b>{total}</b>"
        + (f", ошибок: <b>{failed}</b>" if failed else "")
    )


def admin_broadcast_done_text(*, sent: int, failed: int, total: int) -> str:
    return screen(
        "📢 <b>Рассылка завершена</b>",
        f"Доставлено: <b>{sent}</b> из <b>{total}</b>.",
        f"Не доставлено: <b>{failed}</b>." if failed else "Все сообщения ушли.",
    )


def admin_bulk_days_menu_text(*, sub_count: int) -> str:
    return screen(
        "⏰ <b>Добавить дни всем</b>",
        f"Активных подписок: <b>{sub_count}</b>.",
        "Срок увеличится и в боте, и на ★ Primary (bulkAdjust).",
        hint="Клиенты получат уведомление. Выберите срок или введите своё число.",
    )


def admin_bulk_days_empty_text() -> str:
    return screen(
        "⏰ <b>Добавить дни всем</b>",
        "Нет активных подписок.",
    )


def admin_bulk_days_custom_prompt_text() -> str:
    return (
        "✏️ <b>Своё число дней</b>\n\n"
        "Отправьте число дней одним сообщением (например <code>14</code>).\n"
        "Максимум: <b>3650</b>."
    )


def admin_bulk_days_confirm_text(*, days: int, sub_count: int) -> str:
    return screen(
        "⏰ <b>Подтверждение</b>",
        f"Продлить <b>{sub_count}</b> активных подписок на <b>{days}</b> дн.?",
        hint="Действие нельзя отменить. На большой базе панель может думать 1–2 минуты.",
    )


def admin_bulk_days_done_text(
    *,
    days: int,
    db_updated: int,
    panel_adjusted: int,
    panel_skipped: int,
    notified: int,
    notify_failed: int,
    error: str | None = None,
) -> str:
    lines = [
        f"Срок +<b>{days}</b> дн.",
        f"БД бота: обновлено <b>{db_updated}</b>.",
        f"Панель: сдвинуто <b>{panel_adjusted}</b>"
        + (f", пропущено <b>{panel_skipped}</b>" if panel_skipped else "")
        + ".",
        f"Уведомлено: <b>{notified}</b>"
        + (f", не доставлено: <b>{notify_failed}</b>" if notify_failed else "")
        + ".",
    ]
    if error:
        lines.append(f"⚠️ {html.escape(error)}")
    return screen("⏰ <b>Массовое продление</b>", *lines)


def _format_admin_dt(raw: str | None) -> str:
    if not raw:
        return "—"
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", ""))
        return dt.strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return str(raw)[:16].replace("T", " ")


def admin_user_sub_last_payment_block(order: Dict[str, Any] | None) -> str:
    """Блок «последняя оплата» для карточки подписки в админке."""
    if not order:
        return ""
    order_type = order.get("order_type") or "new"
    action = _admin_order_type_label(order_type)
    plan = html.escape(str(order.get("plan_name") or "—"))
    amount = _safe_int(order.get("amount"))
    paid = _admin_order_paid_at(order)
    lines = [
        "",
        "💳 <b>Последняя оплата</b> (покупка/продление)",
        f"Тип: <b>{action}</b> · {plan}",
        f"💰 Сумма: <b>{amount} ₽</b>",
        *_admin_discount_lines(order),
        f"🏦 Способ: {_admin_payment_method_line(order)}",
        f"🧾 Заказ: <b>#{order.get('id')}</b>",
        f"🆔 TX Platega: <code>{html.escape(str(order.get('platega_tx_id') or '—'))}</code>",
        f"🕐 {paid}",
    ]
    if str(order.get("platega_tx_id") or "").startswith("test-"):
        lines.append("⚠️ <i>Тестовый платёж</i>")
    return "\n".join(lines)


def admin_user_sub_grant_block(grant: Dict[str, Any] | None) -> str:
    """Grant-промокод, которым выдана/продлена подписка."""
    if not grant:
        return ""
    code = html.escape(str(grant.get("code") or "—"))
    when = _format_admin_dt(grant.get("used_at"))
    plan_id = (grant.get("plan_ids") or "").split(",")[0].strip()
    plan_line = ""
    if plan_id:
        from config.plans import get_plan

        plan = get_plan(plan_id)
        if plan:
            plan_line = (
                f"\n📦 Тариф: <b>{html.escape(plan['name'])}</b> "
                f"({plan['days']} дн.)"
            )
        else:
            plan_line = f"\n📦 Тариф: <code>{html.escape(plan_id)}</code>"
    return (
        "\n\n🎟 <b>Промокод (grant)</b>\n"
        f"Код: <code>{code}</code>\n"
        f"Когда: <b>{when}</b>"
        f"{plan_line}"
    )


def admin_user_sub_trial_block(trial: Dict[str, Any] | None) -> str:
    if not trial:
        return ""
    when = _format_admin_dt(trial.get("granted_at"))
    return (
        "\n\n🎁 <b>Пробный период</b>\n"
        f"Выдан: <b>{when}</b>"
    )


def admin_client_network_block(data: ClientNetworkData) -> str:
    heading = "\n\n🌐 <b>Сетевые данные</b>\n"
    if data.status == "not_found":
        return heading + "Клиент не найден на панели."
    if data.status != "ok":
        return heading + "Данные временно недоступны."
    samara = timezone(timedelta(hours=4))
    last = (
        data.last_online.astimezone(samara).strftime("%d.%m.%Y %H:%M:%S") + " (Самара, UTC+4)"
        if data.last_online else "нет данных"
    )
    used = (data.up + data.down) / (1024 ** 3)
    updated = data.fetched_at.astimezone(samara).strftime("%H:%M:%S")
    return (
        heading + f"Последний онлайн: <b>{last}</b>\n"
        f"Использовано: <b>{used:.2f} GiB</b>\n"
        f"<i>Счётчик панели с момента сброса. Обновлено: {updated} (UTC+4)</i>"
    )


def admin_user_sub_detail_text(
    *,
    kind: str,
    label: str,
    tg_id: int,
    sub_id: int,
    client_email: str,
    end_date: str,
    sub_link_id: str | None,
    display_name: str | None = None,
    last_order: Dict[str, Any] | None = None,
    grant_use: Dict[str, Any] | None = None,
    trial_grant: Dict[str, Any] | None = None,
    network_data: ClientNetworkData | None = None,
) -> str:
    display = (display_name or "").strip()
    name_line = f"Название: <b>{html.escape(display)}</b>\n" if display else ""
    end_s = (end_date or "")[:10] or "—"
    origin = ""
    origin += admin_user_sub_last_payment_block(last_order)
    origin += admin_user_sub_grant_block(grant_use)
    origin += admin_user_sub_trial_block(trial_grant)
    if not last_order and not grant_use and not trial_grant:
        origin = (
            "\n\n💳 <b>Источник</b>\n"
            "<i>Нет paid-заказов, grant-промо и trial-записи</i>\n"
            "(возможно, выдана вручную / старые данные)"
        )
    return (
        "👤 <b>Подписка клиента</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"Тип: {kind}\n"
        f"Имя: {label}\n"
        f"TG ID: <code>{tg_id}</code>\n"
        f"{name_line}"
        f"Подписка: <code>#{sub_id}</code>\n"
        f"Клиент: <code>{html.escape(str(client_email or '—'))}</code>\n"
        f"До: <b>{end_s}</b>\n"
        f"subId: <code>{html.escape(str(sub_link_id or '—'))}</code>"
        f"{admin_client_network_block(network_data) if network_data else ''}"
        f"{origin}"
    )


def admin_sub_orders_list_text(
    orders: list[Dict[str, Any]],
    *,
    sub_id: int,
    page: int,
    total_count: int,
    page_size: int,
) -> str:
    from ui.theme import SEP

    title = f"🧾 <b>Чеки · подписка #{sub_id}</b>"
    if total_count == 0:
        return screen(
            title,
            "📭 <i>Оплаченных заказов по этой подписке нет.</i>",
            hint="Trial / grant-промо или заказ ещё не привязан",
        )
    if not orders:
        return screen(title, "На этой странице записей нет.")

    start = page * page_size + 1
    end = start + len(orders) - 1
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    cards: list[str] = []
    for idx, order in enumerate(orders):
        if idx > 0:
            cards.append(SEP)
        cards.append(_admin_order_list_card(order))
    return screen(
        title,
        (
            f"📄 Стр. <b>{page + 1}</b>/{total_pages} · "
            f"<b>{start}–{end}</b> из <b>{total_count}</b>"
        ),
        "\n".join(cards),
        hint="Нажмите чек — полная информация по платежу",
    )


def admin_debug_order_detail_text(order: Dict[str, Any]) -> str:
    paid = _admin_order_paid_at(order)
    created_raw = order.get("created_at") or ""
    try:
        created = (
            datetime.fromisoformat(str(created_raw).replace("Z", "")).strftime("%d.%m.%Y %H:%M")
            if created_raw
            else "—"
        )
    except ValueError:
        created = str(created_raw)[:16].replace("T", " ") or "—"
    order_type = order.get("order_type") or "new"
    action = "Продление" if order_type == "extend" else "Покупка"
    method_key = (order.get("payment_method") or "").strip()
    method_line = ""
    if method_key:
        from config.payments import get_payment_method_by_key

        method = get_payment_method_by_key(method_key)
        if method:
            method_line = f"🏦 Способ: {method['emoji']} <b>{method['name']}</b>\n"

    lines = [
        f"🧾 <b>Заказ #{order.get('id')}</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Статус: <b>{_admin_order_status_label(order.get('status'))}</b>",
        f"👤 Клиент: {_admin_order_user_label(order)}",
        f"🆔 TG ID: <code>{order.get('tg_id')}</code>",
        "",
        f"📦 {action}: <b>{html.escape(str(order.get('plan_name') or '—'))}</b>",
        f"💰 Сумма: <b>{_safe_int(order.get('amount'))} ₽</b>",
    ]
    if order.get("original_amount") and _safe_int(order.get("original_amount")) != _safe_int(
        order.get("amount")
    ):
        lines.append(f"💵 Без скидки: <b>{_safe_int(order['original_amount'])} ₽</b>")
    if method_line:
        lines.append(method_line.rstrip())
    lines.extend(_admin_discount_lines(order))
    lines += [
        "",
        f"🆔 TX Platega: <code>{order.get('platega_tx_id') or '—'}</code>",
        *_admin_order_subscription_lines(order),
        "",
        f"🕐 Создан: <b>{created or '—'}</b>",
    ]
    if (order.get("status") or "").strip() == "paid":
        lines.append(f"🕐 Оплачен: <b>{paid or '—'}</b>")
    elif (order.get("status") or "").strip() == "failed":
        lines.append("🕐 Оплата: <b>не прошла</b>")
    else:
        lines.append(f"🕐 Оплачен: <b>{paid or '—'}</b>")
    if str(order.get("platega_tx_id") or "").startswith("test-"):
        lines += ["", "⚠️ <i>Тестовый режим — оплата симулирована</i>"]
    return "\n".join(lines)


def admin_debug_order_user_message_to_client(
    order: Dict[str, Any],
    body: str,
) -> str:
    plan = html.escape(str(order.get("plan_name") or "—"))
    safe_body = html.escape(body.strip())
    return screen(
        "💬 <b>Сообщение от поддержки</b>",
        (
            f"По заказу <b>#{order.get('id')}</b> ({plan}) оплата не прошла.\n\n"
            f"{safe_body}"
        ),
        hint="Если нужна помощь — откройте «Поддержка» в главном меню бота.",
    )


def _order_payment_lines(order: Dict[str, Any]) -> list[str]:
    order_type = order.get("order_type") or "new"
    action = "Продление" if order_type == "extend" else "Покупка"
    paid = (order.get("paid_at") or order.get("created_at") or "")[:16].replace("T", " ")
    lines = [
        f"📦 {action}: <b>{order.get('plan_name') or '—'}</b>",
        f"💰 Сумма: <b>{order.get('amount') or 0} ₽</b>",
        f"🆔 ID заказа: <code>{order.get('id')}</code>",
        f"🆔 ID транзакции Platega: <code>{order.get('platega_tx_id') or '—'}</code>",
        f"🕐 Оплачен: <b>{paid or '—'}</b>",
    ]
    lines.extend(_admin_discount_lines(order))
    return lines


def refund_pick_text() -> str:
    return screen(
        "💸 <b>Запрос на возврат</b>",
        hint="Выберите оплату, по которой хотите оформить возврат:",
    )


def refund_confirm_text(order: Dict[str, Any]) -> str:
    return screen(
        "💸 <b>Подтверждение возврата</b>",
        "Возврат по оплате:\n\n" + "\n".join(_order_payment_lines(order)),
        hint="Отправить запрос администратору? Подписка останется активной до решения.",
    )


def refund_request_sent_text(ticket_id: int) -> str:
    return screen(
        "💸 <b>Запрос отправлен</b>",
        f"Тикет <code>#{ticket_id}</code> создан — администратор рассмотрит ваш запрос.",
        hint="Переписка: «Подписка» → <b>Тикет возврата</b>.",
    )


def support_menu_text(tickets: list) -> str:
    open_count = len([t for t in tickets if t.get("category") != "refund"])
    status = (
        f"Открытых обращений: <b>{open_count}</b>"
        if open_count
        else "Открытых обращений нет — мы на связи."
    )
    return screen(
        "💬 <b>Поддержка</b>",
        status,
        hint="Создайте новое обращение или выберите тикет из списка.",
    )


def ticket_view_text(
    ticket: Dict[str, Any],
    *,
    recent_messages: list[Dict[str, Any]] | None = None,
    msg_count: int = 0,
) -> str:
    from db.tickets import category_label, STATUS_OPEN
    from bot.ticket_chat import format_ticket_message_snippet
    cat = category_label(ticket["category"])
    status = "открыт" if ticket.get("status") == STATUS_OPEN else "закрыт"
    lines = [
        f"📁 Категория: <b>{cat}</b>",
        f"📌 Статус: <b>{status}</b>",
        f"🕐 Создан: {(ticket.get('created_at') or '')[:16]}",
        f"💬 Сообщений: <b>{msg_count}</b>",
    ]
    if ticket.get("client_email"):
        lines.append(f"👤 Клиент: <code>{ticket['client_email']}</code>")
    if ticket.get("order_id"):
        lines += [
            f"🧾 Заказ: <code>#{ticket['order_id']}</code>",
            f"📦 Тариф: <b>{ticket.get('plan_name') or '—'}</b>",
            f"💰 Сумма: <b>{ticket.get('order_amount') or '—'} ₽</b>",
            f"🆔 TX Platega: <code>{ticket.get('platega_tx_id') or '—'}</code>",
        ]
    if recent_messages:
        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━")
        if len(recent_messages) == 1:
            lines.append("💬 <b>Сообщение:</b>")
        elif msg_count <= len(recent_messages):
            lines.append("💬 <b>Переписка:</b>")
        else:
            lines.append(f"💬 <b>Последние сообщения</b> (показано {len(recent_messages)} из {msg_count}):")
        for m in recent_messages:
            lines.append(format_ticket_message_snippet(m, viewer_is_admin=False))

    hint = (
        "Нажмите «Начать переписку», чтобы написать администратору."
        if ticket.get("status") == STATUS_OPEN
        else None
    )
    return screen(f"🎫 <b>Тикет #{ticket['id']}</b>", "\n".join(lines), hint=hint)


def ticket_session_banner_text(
    ticket_id: int,
    category: str,
    *,
    is_new: bool = False,
    recent_messages: list[Dict[str, Any]] | None = None,
) -> str:
    from db.tickets import category_label
    from bot.ticket_chat import format_ticket_message_snippet
    title = "🎫 <b>Новый тикет</b>" if is_new else "🔴 <b>Активная переписка</b>"
    body_lines = [
        f"Тикет <code>#{ticket_id}</code> · {category_label(category)}",
    ]
    if recent_messages:
        body_lines.append("")
        body_lines.append("━━━━━━━━━━━━━━━━")
        body_lines.append("💬 <b>Последние сообщения:</b>")
        for m in recent_messages:
            body_lines.append(format_ticket_message_snippet(m, viewer_is_admin=False))
        body_lines.append("━━━━━━━━━━━━━━━━")
    body_lines.append("Отправляйте текст, фото или голосовые — всё дойдёт до администратора.")
    return screen(
        title,
        "\n".join(body_lines),
        hint="«Завершить переписку» — выйти из режима (тикет останется открытым).",
    )


def ticket_created_text(ticket_id: int) -> str:
    return f"✅ Тикет <code>#{ticket_id}</code> создан — можно писать сообщения."


def refund_ticket_approved_user_text(ticket: Dict[str, Any]) -> str:
    ticket_id = ticket["id"]
    blocks = [
        f"Тикет <code>#{ticket_id}</code> закрыт.",
        "Возврат выполняется через платёжную систему.\n"
        "После подтверждения доступ к подписке скорректируется автоматически.\n"
        "Мы пришлём отдельное уведомление, когда возврат подтвердят.",
    ]
    if ticket.get("order_id"):
        blocks.append("\n".join([
            f"🧾 Заказ: <code>#{ticket['order_id']}</code>",
            f"📦 Тариф: <b>{ticket.get('plan_name') or '—'}</b>",
            f"💰 Сумма: <b>{ticket.get('order_amount') or '—'} ₽</b>",
        ]))
    return screen("✅ <b>Возврат одобрен</b>", *blocks)


def refund_ticket_rejected_user_text(ticket: Dict[str, Any]) -> str:
    ticket_id = ticket["id"]
    blocks = [
        f"Тикет <code>#{ticket_id}</code> закрыт.",
    ]
    if ticket.get("order_id"):
        blocks.append("\n".join([
            f"🧾 Заказ: <code>#{ticket['order_id']}</code>",
            f"📦 Тариф: <b>{ticket.get('plan_name') or '—'}</b>",
            f"💰 Сумма: <b>{ticket.get('order_amount') or '—'} ₽</b>",
        ]))
    return screen(
        "❌ <b>Возврат отклонён</b>",
        *blocks,
        hint="Если остались вопросы — напишите в поддержку.",
    )


def refund_admin_text(
    tg_id: int,
    username: Optional[str],
    first_name: Optional[str],
    sub: Dict[str, Any],
    order: Dict[str, Any],
) -> str:
    user = f"@{username}" if username else (first_name or str(tg_id))
    lines = [
        "💸 <b>Запрос на возврат</b>",
        "",
        f"👤 Пользователь: {user} (<code>{tg_id}</code>)",
        f"📅 Подписка до: {format_date(sub['end_date'])}",
        f"👤 Клиент: <code>{sub['client_email']}</code>",
        f"🆔 Подписка #{sub['id']}",
        "",
        "💳 <b>Оплата для возврата:</b>",
        *_order_payment_lines(order),
    ]
    return "\n".join(lines)


def pending_payment_text(
    plan: Plan,
    method_name: str,
    *,
    extend: bool = False,
    has_active_sub: bool = False,
    quote: PriceQuote | None = None,
    expires_in: str | None = None,
    test_mode: bool = False,
    status_note: str | None = None,
) -> str:
    is_renewal = extend or has_active_sub
    action = "Продление" if is_renewal else "Тариф"
    if quote and quote.has_discount:
        price_part = f"<s>{quote.base_price}</s> {money(quote.final_price)}"
    elif quote:
        price_part = money(quote.final_price)
    else:
        price_part = money(plan["price"])
    title = "⏳ <b>Ожидаем оплату</b> (тест)" if test_mode else "⏳ <b>Ожидаем оплату</b>"
    lines = [
        f"📦 {action}: <b>{plan['name']}</b> — {price_part}",
        f"💳 Способ: <b>{method_name}</b>",
    ]
    if status_note:
        lines.insert(0, f"⚠️ {status_note}")
    if expires_in:
        if expires_in == "00:00:00":
            lines.append("⏱ <b>Время оплаты истекло</b> — создайте новый заказ")
        else:
            lines.append(f"⏱ Истекает через: <b>{expires_in}</b>")
    else:
        lines.append("⏱ Окно оплаты: <b>30 минут</b> с момента создания счёта")
    if quote and quote.has_discount:
        lines.append(_quote_discount_line(quote, with_amount=False))
    renewal = renewal_hint(extend=extend, has_active_sub=has_active_sub)
    if renewal:
        lines.append(renewal)
    if test_mode:
        hint = (
            "<i>Тест: таймер ~30 мин, как у Platega.</i>\n"
            "Кнопки ниже симулируют проверку, оплату, webhook и отмену."
        )
    else:
        hint = (
            "После оплаты ключ выдаётся автоматически.\n"
            "Уже оплатили? Нажмите «Проверить оплату»."
        )
    return screen(title, "\n".join(lines), hint=hint)


def promo_enter_text(*, from_purchase: bool = False) -> str:
    back_hint = "«Назад к покупке»" if from_purchase else "«Главное меню»"
    return screen(
        "🎟 <b>Промокод</b>",
        "• <b>Бесплатный тариф</b> — активируется сразу\n"
        "• <b>Скидка</b> — применится к ближайшей оплате в течение 7 дней",
        hint=f"Отправьте код следующим сообщением. Отмена: /start или {back_hint}.",
    )


_REFERRAL_PROGRAM_TITLE = "👥 <b>Реферальная программа</b>"


def _referral_friend_display_name(f: dict, *, max_len: int = 36) -> str:
    import html
    name = f.get("first_name") or f.get("username") or str(f.get("referred_tg_id"))
    name = str(name).strip()
    if len(name) > max_len:
        name = name[: max_len - 1] + "…"
    return html.escape(name)


def _referral_friend_line(f: dict) -> str:
    paid_orders = int(f.get("paid_orders") or 0)
    if f.get("active_end"):
        status = "✅ активен"
    elif paid_orders:
        status = "⏸ истёк"
    else:
        status = "— без оплаты"
    return f"• {_referral_friend_display_name(f)} · {status}"


def _referral_list_notice(shown_count: int) -> str:
    return f"<i>Указаны последние {shown_count} привязанных</i>"


def _referral_program_screen(
    base_lines: list[str],
    friend_lines: list[str],
    *,
    shown_count: int,
    invited: int,
) -> str:
    lines = list(base_lines)
    if friend_lines:
        lines.append("")
        friend_block = ["<b>Приглашённые:</b>", *friend_lines]
        if invited > shown_count:
            friend_block.append(_referral_list_notice(shown_count))
        lines.append(quote_block(*friend_block))
    return screen(_REFERRAL_PROGRAM_TITLE, "\n".join(lines))


def _fit_referral_friend_lines(
    base_lines: list[str],
    friends: list[dict],
    *,
    invited: int,
    text_limit: int,
) -> str:
    from bot.ui_helpers import TELEGRAM_SAFE_LIMIT

    limit = min(text_limit, TELEGRAM_SAFE_LIMIT)
    all_lines = [_referral_friend_line(f) for f in friends]
    shown: list[str] = []

    for line in all_lines:
        candidate = shown + [line]
        text = _referral_program_screen(
            base_lines,
            candidate,
            shown_count=len(candidate),
            invited=invited,
        )
        if len(text) > limit:
            break
        shown = candidate

    while shown:
        text = _referral_program_screen(
            base_lines,
            shown,
            shown_count=len(shown),
            invited=invited,
        )
        if len(text) <= limit:
            return text
        shown = shown[:-1]

    return _referral_program_screen(base_lines, [], shown_count=0, invited=invited)


def referral_program_text(
    *,
    link: str,
    invited: int,
    paid: int,
    active: int,
    earned_days: int,
    tier_percent: int,
    pending_days: int,
    friends: list[dict],
) -> str:
    from bot.ui_helpers import TELEGRAM_SAFE_LIMIT
    from config.referral import (
        REFERRAL_PAYMENT_BONUS_DAYS,
        REFERRAL_TIER_MAX_PERCENT,
        REFERRAL_WELCOME_BONUS_DAYS,
        REFERRAL_WELCOME_DISCOUNT_PERCENT,
    )

    stats_lines = [
        f"📊 Приглашено: <b>{invited}</b> · оплатили: <b>{paid}</b> · активны: <b>{active}</b>",
        f"🎁 Заработано дней: <b>{earned_days}</b>",
    ]
    if pending_days > 0:
        stats_lines.append(
            f"⏳ В очереди: <b>{pending_days}</b> дн. (применятся к вашей подписке)"
        )

    base_lines = [
        f"🔗 <b>Ваша ссылка:</b>\n<code>{link}</code>",
        "",
        quote_block(
            "<b>Для друга</b> (первая оплата по ссылке):",
            f"• скидка <b>{REFERRAL_WELCOME_DISCOUNT_PERCENT}%</b> + <b>{REFERRAL_WELCOME_BONUS_DAYS} дн.</b>",
            "",
            "<b>Для вас:</b>",
            f"• скидка <b>{tier_percent}%</b> на тарифы (макс. {REFERRAL_TIER_MAX_PERCENT}%), пока у приглашённых активна подписка",
            f"• <b>+{REFERRAL_PAYMENT_BONUS_DAYS} дн.</b> за каждую оплату друга",
        ),
        "",
        quote_block(*stats_lines),
    ]
    if not friends:
        return _referral_program_screen(base_lines, [], shown_count=0, invited=invited)
    return _fit_referral_friend_lines(
        base_lines,
        friends,
        invited=invited,
        text_limit=TELEGRAM_SAFE_LIMIT,
    )


def promo_applied_text(code: str, discount: int, final_price: int) -> str:
    return screen(
        f"✅ Промокод <code>{code}</code> применён",
        f"Скидка: <b>−{discount} ₽</b> · к оплате: {money(final_price)}",
    )


def admin_plans_text(plans: list) -> str:
    lines = [
        "💰 <b>Цены тарифов</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        "Нажмите тариф, чтобы изменить цену.",
        "✏️ — цена отличается от дефолта в config/plans.py",
        "",
    ]
    for p in plans:
        default = p.get("default_price", p["price"])
        mark = " ✏️" if p["price"] != default else ""
        lines.append(f"• <b>{p['name']}</b>: {p['price']} ₽{mark}")
    return "\n".join(lines)


def _promo_admin_summary(p: dict) -> str:
    from db.promo_codes import grant_plan_id, is_grant_promo

    if is_grant_promo(p):
        plan_id = grant_plan_id(p) or "?"
        return f"🎁 тариф <code>{plan_id}</code>"
    if p["discount_type"] == "percent":
        return f"{p['discount_value']}%"
    return f"{p['discount_value']} ₽"


def admin_promos_text(promos: list) -> str:
    if not promos:
        return (
            "🎟 <b>Промокоды</b>\n"
            "━━━━━━━━━━━━━━━━\n\n"
            "Промокодов пока нет.\n"
            "Создайте первый — кнопка ниже."
        )
    lines = [
        "🎟 <b>Промокоды</b>",
        "━━━━━━━━━━━━━━━━",
        "",
        f"Всего: <b>{len(promos)}</b>",
        "",
    ]
    for p in promos:
        status = "✅" if p.get("is_active") else "⏸"
        disc = _promo_admin_summary(p)
        uses = p.get("used_count") or 0
        max_u = p.get("max_uses")
        uses_str = f"{uses}/{max_u}" if max_u else f"{uses}/∞"
        per_user = p.get("per_user_limit")
        user_lim = "∞" if not per_user else str(per_user)
        lines.append(
            f"{status} <code>{p['code']}</code> — {disc}, "
            f"всего: {uses_str}, на юзера: {user_lim}"
        )
    return "\n".join(lines)


def admin_promo_detail_text(p: dict) -> str:
    from config.plans import get_plan
    from db.promo_codes import grant_plan_id, is_grant_promo

    uses = p.get("used_count") or 0
    max_u = p.get("max_uses")
    uses_str = f"{uses} / {max_u}" if max_u else f"{uses} / ∞ всего"
    per_user = p.get("per_user_limit")
    per_user_str = "∞" if not per_user else str(per_user)
    valid = p.get("valid_until")
    valid_str = valid[:10] if valid else "без срока"
    status = "активен" if p.get("is_active") else "отключён"

    if is_grant_promo(p):
        plan_id = grant_plan_id(p) or "—"
        plan = get_plan(plan_id)
        plan_line = f"<b>{plan['name']}</b> (<code>{plan_id}</code>)" if plan else f"<code>{plan_id}</code>"
        kind_line = f"Тип: <b>бесплатный тариф</b>\nТариф: {plan_line}"
    else:
        disc = _promo_admin_summary(p)
        plans = (p.get("plan_ids") or "").strip() or "все тарифы"
        kind_line = f"Тип: <b>скидка при оплате</b>\nСкидка: <b>{disc}</b>\nТарифы: <code>{plans}</code>"

    return (
        f"🎟 <b>Промокод {p['code']}</b>\n"
        "━━━━━━━━━━━━━━━━\n\n"
        f"{kind_line}\n"
        f"Статус: {status}\n"
        f"Использований: {uses_str}\n"
        f"На пользователя: <b>{per_user_str}</b> раз\n"
        f"Действует до: {valid_str}"
    )


def admin_promo_uses_text(
    promo: dict,
    uses: list[dict],
    page: int,
    total_pages: int,
    total_count: int,
) -> str:
    lines = [
        f"👥 <b>Активации промокода <code>{promo.get('code')}</code></b>",
        f"Всего активаций: <b>{total_count}</b> (стр. {page + 1}/{total_pages})",
        "━━━━━━━━━━━━━━━━",
        "",
    ]
    if not uses:
        lines.append("<i>Активаций пока нет.</i>")
    else:
        for idx, u in enumerate(uses, 1):
            is_rev = bool(u.get("is_revoked"))
            status = "🚫 <b>ОТОЗВАН</b>" if is_rev else "✅ Активен"
            uname = f"@{u['username']}" if u.get("username") else f"ID <code>{u['tg_id']}</code>"
            date = str(u.get("used_at") or "")[:19]
            lines.append(f"{idx}. {uname} — {status} (<code>{date}</code>)")
    lines.append("\n<i>Выберите пользователя ниже для информации или отзыва тарифа.</i>")
    return "\n".join(lines)


def admin_promo_use_detail_text(use: dict) -> str:
    is_rev = bool(use.get("is_revoked"))
    status = "🚫 <b>Отозван</b>" if is_rev else "✅ <b>Активен</b>"
    uname = f"@{use['username']}" if use.get("username") else "—"
    fname = use.get("first_name") or "—"
    end_date = use.get("end_date") or "—"
    lines = [
        f"🎫 <b>Активация #{use['use_id']} (промокод <code>{use.get('code')}</code>)</b>",
        "━━━━━━━━━━━━━━━━",
        f"👤 Пользователь: {uname} ({fname})",
        f"🆔 Telegram ID: <code>{use['tg_id']}</code>",
        f"📅 Дата активации: <code>{str(use.get('used_at') or '')[:19]}</code>",
        f"📊 Статус: {status}",
    ]
    if is_rev:
        lines.append(f"⏰ Дата отзыва: <code>{str(use.get('revoked_at') or '')[:19]}</code>")
    if use.get("subscription_id"):
        sub_active = "✅ да" if use.get("sub_is_active") else "❌ нет"
        lines.extend([
            "",
            f"🔑 Подписка ID: <b>#{use['subscription_id']}</b>",
            f"👤 Email клиента: <code>{use.get('client_email') or '—'}</code>",
            f"⏱ Окончание подписки: <code>{end_date}</code>",
            f"⚡ Подписка активна: {sub_active}",
        ])
    return "\n".join(lines)


def download_clients_menu_text(*, ios_guide_url: str = "") -> str:
    """Экран выбора приложения для скачивания (Happ или INCY)."""
    from config.client_downloads import CLIENT_ORDER, get_client_catalog

    blocks: list[str] = []
    for key in CLIENT_ORDER:
        catalog = get_client_catalog(key)
        if catalog is not None:
            blocks.append(f"{catalog.emoji} <b>{catalog.name}</b>\n{catalog.short_desc}")

    ios_note = (
        "🍏 <i>На iPhone оба приложения сейчас недоступны в российском App Store — "
        "нужен зарубежный регион Apple ID."
    )
    if ios_guide_url:
        ios_note += f' <a href="{html.escape(ios_guide_url, quote=True)}">Инструкция по смене региона</a>.'
    ios_note += "</i>"
    blocks.append(ios_note)

    return screen(
        "📲 <b>Скачать приложение</b>",
        "\n\n".join(blocks),
        hint="Выберите приложение ниже 👇",
    )


def download_platform_menu_text(client_key: str) -> str:
    """Экран выбора платформы для выбранного приложения."""
    from config.client_downloads import get_client_catalog

    catalog = get_client_catalog(client_key)
    if catalog is None:
        return screen("📲 <b>Скачать приложение</b>", "Приложение не найдено.")

    return screen(
        f"{catalog.emoji} <b>Скачать {catalog.name}</b>",
        catalog.short_desc,
        "ℹ️ Платформы с пометкой <b>⚠️ РФ</b> имеют региональные ограничения в российском App Store.",
        hint="Выберите вашу платформу 👇",
    )


def download_platform_links_text(
    client_key: str,
    platform_key: str,
    *,
    ios_guide_url: str = "",
) -> str:
    """Экран проверенных ссылок скачивания для пары (клиент, платформа)."""
    from config.client_downloads import get_platform_download

    found = get_platform_download(client_key, platform_key)
    if found is None:
        return screen("📲 <b>Скачать приложение</b>", "Платформа не найдена.")

    catalog, plat = found
    option_lines: list[str] = []
    for opt in plat.options:
        line = f"• <b>{html.escape(opt.label)}</b>"
        if opt.note:
            line += f"\n   <i>{html.escape(opt.note)}</i>"
        option_lines.append(line)

    blocks: list[str] = []
    if option_lines:
        blocks.append("<b>Доступные варианты:</b>\n" + "\n".join(option_lines))

    if plat.note:
        note_lines = [html.escape(plat.note)]
        if plat.ru_region_guide and ios_guide_url:
            note_lines.append(
                f'📘 <a href="{html.escape(ios_guide_url, quote=True)}">'
                "Инструкция по смене региона App Store</a>"
            )
        blocks.append(quote_block(*note_lines))

    blocks.append(
        "🛡 <i>Все ссылки ведут только на официальные источники разработчика "
        "(GitHub Releases, App Store, Google Play).</i>"
    )

    return screen(
        f"{catalog.emoji} <b>{html.escape(plat.title)}</b>",
        *blocks,
        hint="Нажмите на нужную кнопку ниже для скачивания 👇",
    )
