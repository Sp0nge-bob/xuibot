"""Единая дизайн-система текстов и подписей кнопок VPN Bot."""
from __future__ import annotations

import html
from datetime import datetime
from typing import Iterable, Optional

from config.plans import Plan

SEP = "────────────────"


def brand_name() -> str:
    """Отображаемое имя сервиса (BOT_BRAND в .env)."""
    from config.settings import settings

    name = (settings.BOT_BRAND or "").strip()
    return name or "VPN Bot"

# Подписи inline-кнопок
BTN_HOME = "🏠 Главное меню"
BTN_BACK = "◀️ Назад"
BTN_BACK_TARIFFS = "◀️ К покупке"
BTN_PAY = "💳 Оплатить"
BTN_CHECK_PAY = "🔄 Проверить оплату"
BTN_SUPPORT = "💬 Написать в поддержку"
BTN_TRIAL = "🎁 Пробный период (3 дня)"
BTN_TARIFFS = "🛒 Покупка"
BTN_SUBSCRIPTION = "⚙️ Подписка"
BTN_PROMO = "🎟 Промокод"
BTN_REFERRAL = "👥 Реферальная программа"
BTN_REFERRALS_SHORT = "👥 Рефералы"
BTN_LINK_EMAIL = "✉️ Привязать почту"
BTN_CHANGE_EMAIL = "🔄 Сменить почту"
BTN_UNLINK_EMAIL = "❌ Отвязать почту"
BTN_PURCHASE_PROMO = "🎟 Применить промокод"
BTN_PURCHASE_PLANS = "📦 Выбрать тариф"
BTN_EXIT = "🚪 Выход"
BTN_SUPPORT_SHORT = "💬 Поддержка"
BTN_FAQ = "❓ FAQ"
BTN_HELP_HUB = "💬 Помощь и FAQ"
BTN_POLICY = "📄 Документы"
BTN_DOWNLOAD_CLIENTS = "📲 Скачать Happ / INCY"
BTN_PRIVACY_POLICY = "📄 Политика конфиденциальности"
BTN_TERMS_OF_SERVICE = "📜 Пользовательское соглашение"
BTN_REFUND_POLICY = "💸 Политика возврата"
BTN_RESUME_PAY = "💳 Вернуться к оплате"


def quote_block(*lines: str) -> str:
    """Обернуть непустые строки в нативную плашку-цитату Telegram <blockquote>."""
    cleaned = [str(line).strip() for line in lines if line is not None and str(line).strip()]
    if not cleaned:
        return ""
    body = "\n".join(cleaned)
    return f"<blockquote>{body}</blockquote>"


def format_email_button_label(email: str | None, *, max_len: int = 20) -> str:
    """Форматирует подпись кнопки почты так, чтобы длинный email не обрезался в 2-колоночной сетке."""
    clean = (email or "").strip()
    if not clean:
        return BTN_LINK_EMAIL
    if len(clean) <= max_len:
        return f"✉️ {clean}"
    if "@" in clean:
        local, domain = clean.split("@", 1)
        avail = max(3, max_len - len(domain) - 2)
        if len(local) > avail:
            short = f"{local[:avail]}…@{domain}"
            if len(short) <= max_len + 2:
                return f"✉️ {short}"
    return f"✉️ {clean[: max_len - 1]}…"


def screen(
    title: str,
    *blocks: str,
    hint: str | None = None,
    footer: str | None = None,
) -> str:
    """Собрать экран: заголовок, разделитель, блоки, подсказка."""
    lines = [title, SEP]
    for block in blocks:
        block = (block or "").strip()
        if block:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(block)
    if hint:
        lines += ["", f"<i>{hint}</i>"]
    if footer:
        lines += ["", footer]
    return "\n".join(lines)


DEFAULT_GREETING_TEMPLATE = "👋 Привет, <b>{name}</b>!{username_line}"


def render_greeting(
    template: Optional[str],
    first_name: Optional[str],
    username: Optional[str] | None = None,
) -> str:
    """Подставить {name}, {username}, {username_line} в шаблон приветствия."""
    tpl = (template or "").strip() or DEFAULT_GREETING_TEMPLATE
    name = html.escape(first_name or "друг")
    uname = html.escape(username or "")
    username_line = f" (@{uname})" if username else ""
    return (
        tpl.replace("{name}", name)
        .replace("{username}", uname)
        .replace("{username_line}", username_line)
    )


def user_chip(
    first_name: Optional[str],
    username: Optional[str] | None = None,
    *,
    template: Optional[str] = None,
) -> str:
    return render_greeting(template, first_name, username)


def money(amount: int | float) -> str:
    return f"<b>{int(amount)} ₽</b>"


def format_date(iso_date: str) -> str:
    try:
        from utils.utc import parse_utc

        dt = parse_utc(iso_date)
        return dt.strftime("%d.%m.%Y")
    except ValueError:
        return iso_date[:10]


def days_left(iso_date: str) -> int:
    """Оставшиеся сутки (округление вверх по оставшемуся времени)."""
    try:
        import math

        from utils.utc import parse_utc, utc_now

        end = parse_utc(iso_date)
        sec = (end - utc_now()).total_seconds()
        if sec <= 0:
            return 0
        return max(0, int(math.ceil(sec / 86400.0)))
    except ValueError:
        return 0


def traffic_label(gb: int) -> str:
    return "безлимит" if not gb else f"{gb} ГБ"


def price_per_month(plan: Plan) -> int:
    days = max(1, int(plan.get("days") or 1))
    return max(1, round(plan["price"] * 30 / days))


def plan_button_label(plan: Plan, *, final_price: int | None = None) -> str:
    price = final_price if final_price is not None else plan["price"]
    ppm_plan = {**plan, "price": price}
    ppm = price_per_month(ppm_plan)
    return f"📦 {plan['name']} · {price} ₽ · ~{ppm} ₽/мес"


def plan_specs_table(plan: Plan, *, quote_final: int | None = None) -> str:
    traffic = traffic_label(plan.get("traffic_gb", 0))
    price_line = money(quote_final if quote_final is not None else plan["price"])
    ppm = price_per_month(plan)
    return "\n".join([
        f"⏱ Срок: <b>{plan['days']} дн.</b>",
        f"📊 Трафик: {traffic}",
        f"💰 Цена: {price_line} · ~{ppm} ₽/мес",
    ])


def renewal_hint(*, extend: bool = False, has_active_sub: bool = False) -> str:
    if extend:
        return "Срок добавится к выбранной подписке."
    if has_active_sub:
        return "После выбора тарифа можно продлить текущую подписку или оформить новую."
    return ""


def bullet_list(items: Iterable[str]) -> str:
    return "\n".join(f"• {item}" for item in items if item)


def numbered_cards(blocks: list[str]) -> str:
    parts: list[str] = []
    for i, block in enumerate(blocks, 1):
        parts.append(f"<b>{i}.</b> {block.strip()}")
    return "\n\n".join(parts)


def error_screen(title: str, what: str, action: str) -> str:
    return screen(
        title,
        what,
        hint=action,
    )