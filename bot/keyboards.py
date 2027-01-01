from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from config.client_downloads import (
    CLIENT_ORDER,
    get_client_catalog,
    get_platform_download,
)
from config.payments import PaymentMethod
from config.plans import Plan
from config.trial import is_trial_email
from services.pricing import PriceQuote
from services.subscription_labels import subscription_short_label

from ui.theme import (
    BTN_BACK,
    BTN_BACK_TARIFFS,
    BTN_CHECK_PAY,
    BTN_HOME,
    BTN_PAY,
    BTN_FAQ,
    BTN_HELP_HUB,
    BTN_POLICY,
    BTN_DOWNLOAD_CLIENTS,
    BTN_PRIVACY_POLICY,
    BTN_PROMO,
    BTN_REFERRAL,
    BTN_REFERRALS_SHORT,
    BTN_LINK_EMAIL,
    BTN_CHANGE_EMAIL,
    BTN_UNLINK_EMAIL,
    BTN_PURCHASE_PROMO,
    BTN_PURCHASE_PLANS,
    BTN_EXIT,
    BTN_RESUME_PAY,
    BTN_SUBSCRIPTION,
    BTN_SUPPORT_SHORT,
    BTN_TARIFFS,
    BTN_TERMS_OF_SERVICE,
    BTN_REFUND_POLICY,
    BTN_TRIAL,
    format_email_button_label,
    plan_button_label,
)


def lockdown_support_kb() -> InlineKeyboardMarkup:
    """Кнопка поддержки на экране техобслуживания."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_SUPPORT_SHORT, callback_data="support")],
    ])


def nav_row(
    back_callback: str | None = None,
    *,
    back_text: str = BTN_BACK,
) -> list[InlineKeyboardButton]:
    """Единая строка навигации: «Назад» (опционально) + «Главное меню»."""
    buttons: list[InlineKeyboardButton] = []
    if back_callback:
        buttons.append(InlineKeyboardButton(text=back_text, callback_data=back_callback))
    buttons.append(InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu"))
    return buttons


def main_menu_kb(
    *,
    trial_available: bool = False,
    pending_tx_id: str | None = None,
    user_email: str | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if pending_tx_id:
        rows.append([InlineKeyboardButton(
            text=BTN_RESUME_PAY,
            callback_data=f"resume_pay:{pending_tx_id}",
        )])
    if trial_available:
        rows.append([InlineKeyboardButton(text=BTN_TRIAL, callback_data="trial_offer")])
    rows += [
        [
            InlineKeyboardButton(text=BTN_TARIFFS, callback_data="tariffs"),
            InlineKeyboardButton(text=BTN_SUBSCRIPTION, callback_data="manage_sub"),
        ],
        [
            InlineKeyboardButton(text=BTN_HELP_HUB, callback_data="help_hub"),
            InlineKeyboardButton(text=BTN_REFERRALS_SHORT, callback_data="referral_program"),
        ],
        [
            InlineKeyboardButton(text=BTN_POLICY, callback_data="project_policy"),
            InlineKeyboardButton(
                text=format_email_button_label(user_email),
                callback_data="link_email_menu",
            ),
        ],
        [
            InlineKeyboardButton(text=BTN_DOWNLOAD_CLIENTS, callback_data="dl_clients"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def download_client_choice_kb() -> InlineKeyboardMarkup:
    """Выбор VPN-клиента (Happ / INCY) для скачивания."""
    client_buttons: list[InlineKeyboardButton] = []
    for key in CLIENT_ORDER:
        catalog = get_client_catalog(key)
        if catalog is not None:
            client_buttons.append(
                InlineKeyboardButton(
                    text=catalog.button_label,
                    callback_data=f"dl_app:{catalog.key}",
                )
            )
    return InlineKeyboardMarkup(inline_keyboard=[
        client_buttons,
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def download_platform_choice_kb(client_key: str) -> InlineKeyboardMarkup:
    """Выбор платформы (2+2+1) для скачивания выбранного приложения."""
    catalog = get_client_catalog(client_key)
    rows: list[list[InlineKeyboardButton]] = []
    if catalog is not None:
        buf: list[InlineKeyboardButton] = []
        for plat in catalog.platforms:
            btn_text = f"{plat.label} {plat.button_suffix}".strip()
            buf.append(
                InlineKeyboardButton(
                    text=btn_text,
                    callback_data=f"dl_plat:{catalog.key}:{plat.key}",
                )
            )
            if len(buf) == 2:
                rows.append(buf)
                buf = []
        if buf:
            rows.append(buf)
    rows.append(nav_row(back_callback="dl_clients"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def download_platform_links_kb(
    client_key: str,
    platform_key: str,
    *,
    ios_guide_url: str = "",
) -> InlineKeyboardMarkup:
    """Кнопки с проверенными ссылками скачивания для выбранной пары (клиент, платформа)."""
    found = get_platform_download(client_key, platform_key)
    rows: list[list[InlineKeyboardButton]] = []
    back_cb = "dl_clients"
    if found is not None:
        catalog, plat = found
        back_cb = f"dl_app:{catalog.key}"
        option_urls: set[str] = set()
        for opt in plat.options:
            option_urls.add(opt.url)
            rows.append([InlineKeyboardButton(text=opt.label, url=opt.url)])
        if plat.ru_region_guide and ios_guide_url:
            rows.append([
                InlineKeyboardButton(
                    text="🍏 Инструкция: смена региона App Store",
                    url=ios_guide_url,
                )
            ])
        if catalog.site_url and catalog.site_url not in option_urls:
            rows.append([
                InlineKeyboardButton(
                    text=f"🌐 Официальный сайт ({catalog.site_label})",
                    url=catalog.site_url,
                )
            ])
    rows.append(nav_row(back_callback=back_cb))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def help_hub_kb() -> InlineKeyboardMarkup:
    """Объединённый хаб «Помощь и FAQ» с 3 отдельными кнопками."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="📲 Как подключить подписку",
            callback_data="faq:builtin:activation",
        )],
        [InlineKeyboardButton(
            text=BTN_FAQ,
            callback_data="faq_menu",
        )],
        [InlineKeyboardButton(
            text=BTN_SUPPORT_SHORT,
            callback_data="support",
        )],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def link_email_info_kb(*, user_email: str | None = None, website_url: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    if website_url:
        rows.append([InlineKeyboardButton(text="🌐 Личный кабинет на сайте", url=website_url)])
    if user_email:
        rows.append([InlineKeyboardButton(text=BTN_CHANGE_EMAIL, callback_data="start_link_email")])
        rows.append([InlineKeyboardButton(text=BTN_UNLINK_EMAIL, callback_data="unlink_email_confirm")])
    else:
        rows.append([InlineKeyboardButton(text=BTN_LINK_EMAIL, callback_data="start_link_email")])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cancel_email_link_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="link_email_menu")],
    ])


def unlink_email_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚠️ Да, отвязать почту", callback_data="unlink_email_do")],
        [InlineKeyboardButton(text=BTN_BACK, callback_data="link_email_menu")],
    ])


def purchase_hub_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_PURCHASE_PROMO, callback_data="purchase_promo")],
        [InlineKeyboardButton(text=BTN_PURCHASE_PLANS, callback_data="purchase_plans")],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def back_to_purchase_hub_kb(*, back_callback: str = "tariffs") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        nav_row(back_callback, back_text=BTN_BACK_TARIFFS),
    ])


def project_policy_kb(
    *,
    privacy_url: str,
    terms_url: str,
    refund_url: str | None = None,
) -> InlineKeyboardMarkup:
    from config.legal import get_env_refund_policy_url

    resolved_refund_url = (refund_url or "").strip() or get_env_refund_policy_url()
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_PRIVACY_POLICY, url=privacy_url)],
        [InlineKeyboardButton(text=BTN_TERMS_OF_SERVICE, url=terms_url)],
        [InlineKeyboardButton(text=BTN_REFUND_POLICY, url=resolved_refund_url)],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def _faq_button_title(title: str, *, max_len: int = 42) -> str:
    t = (title or "").strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 1] + "…"


def faq_list_kb(articles: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=_faq_button_title(a["title"]),
            callback_data=f"faq:article:{a['id']}",
        )]
        for a in articles
    ]
    rows.append(nav_row("help_hub"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def faq_article_nav_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ К списку FAQ", callback_data="faq_menu")],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def faq_activation_choice_kb(*, from_faq: bool = True) -> InlineKeyboardMarkup:
    from services.fulfillment_text import get_ios_happ_blocked_url

    ios_url = get_ios_happ_blocked_url()
    incy_label = (
        "🛡 Инструкция INCY (без смены региона РФ)"
        if ios_url
        else "🛡 Инструкция INCY"
    )
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(
            text="📱 Инструкция Happ (со скриншотами)",
            callback_data="faq:activation:happ",
        )],
        [InlineKeyboardButton(
            text=incy_label,
            callback_data="faq:activation:incy",
        )],
    ]
    if ios_url:
        rows.append([InlineKeyboardButton(
            text="🍏 Смена региона App Store (iOS)",
            url=ios_url,
        )])
    if from_faq:
        rows.append(nav_row("help_hub"))
    else:
        rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def faq_activation_client_nav_kb(*, client: str) -> InlineKeyboardMarkup:
    from services.fulfillment_text import get_ios_happ_blocked_url

    ios_url = get_ios_happ_blocked_url()
    rows: list[list[InlineKeyboardButton]] = []
    if client == "happ":
        if ios_url:
            rows.append([InlineKeyboardButton(
                text="🍏 Смена региона App Store (iOS)",
                url=ios_url,
            )])
        rows.append([InlineKeyboardButton(
            text="🛡 Инструкция INCY",
            callback_data="faq:activation:incy",
        )])
    else:
        rows.append([InlineKeyboardButton(
            text="📱 Инструкция Happ",
            callback_data="faq:activation:happ",
        )])
    rows.append([InlineKeyboardButton(text="◀️ Выбор приложения", callback_data="faq:builtin:activation")])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plans_kb(
    plans: list[Plan],
    *,
    extend: bool = False,
    quotes: dict[str, PriceQuote] | None = None,
) -> InlineKeyboardMarkup:
    prefix = "extend_plan" if extend else "select_plan"
    rows = []
    for plan in plans:
        quote = (quotes or {}).get(plan["id"])
        final_price = quote.final_price if quote else None
        rows.append([InlineKeyboardButton(
            text=plan_button_label(plan, final_price=final_price),
            callback_data=f"{prefix}:{plan['id']}",
        )])
    rows.append([InlineKeyboardButton(
        text=BTN_PURCHASE_PROMO,
        callback_data="extend_promo" if extend else "purchase_promo",
    )])
    if extend:
        rows.append(nav_row("manage_sub"))
    else:
        rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_methods_kb(
    plan_id: str,
    *,
    methods: list[PaymentMethod],
    extend: bool = False,
    quote: PriceQuote | None = None,
    back_callback: str | None = None,
    extend_sub_id: int | None = None,
) -> InlineKeyboardMarkup:
    rows = []
    for m in methods:
        if extend and extend_sub_id:
            cb_data = f"pay_extend:{plan_id}:{m['key']}:{extend_sub_id}"
        elif extend:
            cb_data = f"pay_extend:{plan_id}:{m['key']}"
        else:
            cb_data = f"pay:{plan_id}:{m['key']}"
        rows.append([InlineKeyboardButton(
            text=f"{m['emoji']} {m['name']}",
            callback_data=cb_data,
        )])
    if back_callback:
        back_data = back_callback
        back_text = BTN_BACK_TARIFFS
    elif extend:
        back_data = "extend_menu"
        back_text = BTN_BACK
    else:
        back_data = "tariffs"
        back_text = BTN_BACK_TARIFFS
    rows.append(nav_row(back_data, back_text=back_text))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def test_scenario_kb(
    plan_id: str,
    method_key: str,
    *,
    extend: bool = False,
    extend_sub_id: int | None = None,
) -> InlineKeyboardMarkup:
    ext_flag = "1" if extend else "0"
    sub_suffix = f":{extend_sub_id}" if extend and extend_sub_id else ""
    back_prefix = "extend_plan" if extend else "select_plan"
    scenarios = [
        ("✅ Оплачено", "CONFIRMED"),
        ("❌ Отмена", "CANCELED"),
        ("⏳ Ожидание", "PENDING"),
        ("↩️ Возврат", "CHARGEBACKED"),
        ("💥 Ошибка API", "CREATE_ERROR"),
    ]
    rows = [
        [InlineKeyboardButton(
            text=label,
            callback_data=f"test_scenario:{plan_id}:{method_key}:{scenario}:{ext_flag}{sub_suffix}",
        )]
        for label, scenario in scenarios
    ]
    rows.append(nav_row(f"{back_prefix}:{plan_id}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_kb(
    payment_url: str,
    tx_id: str,
    *,
    test_mode: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if payment_url:
        rows.append([InlineKeyboardButton(text=BTN_PAY, url=payment_url)])
    if test_mode:
        rows += [
            [InlineKeyboardButton(
                text="🔍 Не оплачено",
                callback_data=f"test_check_pay:{tx_id}",
            )],
            [InlineKeyboardButton(
                text="✅ Симуляция оплаты",
                callback_data=f"test_sim_pay:{tx_id}",
            )],
            [InlineKeyboardButton(
                text="📡 Webhook: успех",
                callback_data=f"test_sim_webhook:{tx_id}",
            )],
            [
                InlineKeyboardButton(
                    text="❌ Отмена",
                    callback_data=f"test_sim_cancel:{tx_id}",
                ),
                InlineKeyboardButton(
                    text="⏱ Истекло",
                    callback_data=f"test_sim_expired:{tx_id}",
                ),
            ],
            [InlineKeyboardButton(
                text="⚠️ Неверная сумма",
                callback_data=f"test_sim_mismatch:{tx_id}",
            )],
        ]
    else:
        rows.append([InlineKeyboardButton(
            text=BTN_CHECK_PAY,
            callback_data=f"check_pay:{tx_id}",
        )])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _sub_action_label(sub: dict) -> str:
    if is_trial_email(sub.get("client_email")):
        return "🎁 Пробная"
    return subscription_short_label(sub)


def _refund_order_button_label(order: dict) -> str:
    kind = "🔄" if (order.get("order_type") or "new") == "extend" else "📦"
    plan = order.get("plan_name") or "тариф"
    if len(plan) > 12:
        plan = plan[:9] + "..."
    return f"{kind} #{order['id']} · {plan} · {order.get('amount', 0)}₽"


def subscriptions_picker_kb(subs: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=_sub_action_label(sub),
            callback_data=f"manage_sub:{sub['id']}",
        )]
        for sub in subs
    ]
    if len(subs) > 1:
        rows.append([InlineKeyboardButton(
            text="🔍 Поиск по названию",
            callback_data="sub_search_email",
        )])
    if any(not is_trial_email(sub.get("client_email")) for sub in subs):
        rows.append([InlineKeyboardButton(
            text="➕ Купить еще одну",
            callback_data="tariffs",
        )])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sub_email_search_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        nav_row("manage_sub"),
    ])


def subscription_manage_kb(
    sub_id: int,
    *,
    happ_url: str | None = None,
    incy_url: str | None = None,
    refund_tickets: list[dict] | None = None,
    can_request_refund: bool = True,
    can_extend: bool = True,
    is_trial: bool = False,
    back_callback: str = "main_menu",
) -> InlineKeyboardMarkup:
    refund_tickets = refund_tickets or []
    rows: list[list[InlineKeyboardButton]] = []

    # 1 строка: [📱 Добавить в Happ] [🛡 Добавить в INCY]
    client_row: list[InlineKeyboardButton] = []
    if happ_url:
        client_row.append(InlineKeyboardButton(
            text="📱 Добавить в Happ",
            url=happ_url,
        ))
    if incy_url:
        client_row.append(InlineKeyboardButton(
            text="🛡 Добавить в INCY",
            url=incy_url,
        ))
    if client_row:
        rows.append(client_row)

    # 2 строка: [🔄 Продлить подписку] [🔗 QR и инструкция]
    row_2: list[InlineKeyboardButton] = []
    if not is_trial and can_extend:
        row_2.append(InlineKeyboardButton(
            text="🔄 Продлить подписку",
            callback_data=f"extend_sub:{sub_id}",
        ))
    row_2.append(InlineKeyboardButton(
        text="🔗 QR и инструкция",
        callback_data=f"sub_link:{sub_id}",
    ))
    rows.append(row_2)

    # 3 строка: [✏️ Переименовать] [💸 Запросить возврат]
    if not is_trial:
        row_3: list[InlineKeyboardButton] = [
            InlineKeyboardButton(
                text="✏️ Переименовать",
                callback_data=f"sub_rename:{sub_id}",
            ),
        ]
        if can_request_refund:
            row_3.append(InlineKeyboardButton(
                text="💸 Запросить возврат",
                callback_data=f"refund:{sub_id}",
            ))
        rows.append(row_3)

    # Открытые тикеты возврата (если есть)
    for ticket in refund_tickets:
        order_id = ticket.get("order_id")
        label = f"💬 Возврат заказа #{order_id}" if order_id else f"💬 Возврат #{ticket['id']}"
        rows.append([InlineKeyboardButton(
            text=label,
            callback_data=f"ticket_view:{ticket['id']}",
        )])

    # Нижняя строка: [◀️ Назад] [🏠 Главное меню]
    rows.append(nav_row(back_callback))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sub_link_client_picker_kb(sub_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📱 Happ", callback_data=f"sub_link:{sub_id}:happ"),
            InlineKeyboardButton(text="🛡 INCY", callback_data=f"sub_link:{sub_id}:incy"),
        ],
        [
            InlineKeyboardButton(
                text="📲 Инструкция по подключению",
                callback_data="faq:builtin:activation",
            ),
        ],
        nav_row(f"manage_sub:{sub_id}"),
    ])


def sub_link_result_kb(sub_id: int, *, active_client: str = "happ") -> InlineKeyboardMarkup:
    other_btn = (
        InlineKeyboardButton(text="🛡 QR и ключ INCY", callback_data=f"sub_link:{sub_id}:incy")
        if active_client == "happ"
        else InlineKeyboardButton(text="📱 QR и ключ Happ", callback_data=f"sub_link:{sub_id}:happ")
    )
    return InlineKeyboardMarkup(inline_keyboard=[
        [other_btn],
        [InlineKeyboardButton(
            text="📲 Инструкция по подключению",
            callback_data="faq:builtin:activation",
        )],
        nav_row(f"manage_sub:{sub_id}"),
    ])


def support_menu_kb(tickets: list) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for t in tickets:
        if t.get("category") == "refund":
            continue
        cat = "🛠" if t["category"] == "support" else "📁"
        rows.append([InlineKeyboardButton(
            text=f"{cat} Тикет #{t['id']}",
            callback_data=f"ticket_view:{t['id']}",
        )])
    rows.append([InlineKeyboardButton(
        text="➕ Создать обращение",
        callback_data="ticket_create",
    )])
    rows.append(nav_row("help_hub"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ticket_category_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛠 Техподдержка", callback_data="ticket_new:support")],
        [InlineKeyboardButton(text="📁 Другое", callback_data="ticket_new:other")],
        nav_row("support"),
    ])


def ticket_view_kb(
    ticket_id: int,
    *,
    is_open: bool = True,
    is_refund: bool = False,
    subscription_id: int | None = None,
    msg_count: int = 0,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_open:
        rows.append([InlineKeyboardButton(
            text="💬 Начать переписку",
            callback_data=f"ticket_session:{ticket_id}",
        )])
    if msg_count > 0:
        hist_label = f"📜 Вся переписка ({msg_count})" if msg_count > 3 else "📜 Вся переписка"
        rows.append([InlineKeyboardButton(
            text=hist_label,
            callback_data=f"ticket_history:{ticket_id}:1",
        )])
    if is_refund and subscription_id:
        back_data = f"manage_sub:{int(subscription_id)}"
        back_text = BTN_SUBSCRIPTION
    elif is_refund:
        back_data = "manage_sub"
        back_text = BTN_SUBSCRIPTION
    else:
        back_data = "support"
        back_text = BTN_BACK
    rows.append(nav_row(back_data, back_text=back_text))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ticket_history_kb(
    ticket_id: int,
    *,
    page: int,
    total_pages: int,
    is_open: bool = True,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if total_pages > 1:
        nav: list[InlineKeyboardButton] = []
        if page > 1:
            nav.append(InlineKeyboardButton(text="◀️ Ранее", callback_data=f"ticket_history:{ticket_id}:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"📄 {page}/{total_pages}", callback_data=f"ticket_history:{ticket_id}:{page}"))
        if page < total_pages:
            nav.append(InlineKeyboardButton(text="Позже ▶️", callback_data=f"ticket_history:{ticket_id}:{page + 1}"))
        rows.append(nav)
    if is_open:
        rows.append([InlineKeyboardButton(
            text="💬 Написать сообщение",
            callback_data=f"ticket_session:{ticket_id}",
        )])
    rows.append([InlineKeyboardButton(text="« К тикету", callback_data=f"ticket_view:{ticket_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def ticket_session_kb(ticket_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="📜 История переписки",
            callback_data=f"ticket_history:{ticket_id}:1",
        )],
        [InlineKeyboardButton(
            text="⏹ Завершить переписку",
            callback_data=f"ticket_session_end:{ticket_id}",
        )],
        nav_row(f"ticket_view:{ticket_id}", back_text="◀️ К тикету"),
    ])


def payment_failed_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="💬 Обратиться в поддержку",
            callback_data=f"support_from_order:{order_id}",
        )],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def refund_pick_kb(sub_id: int, orders: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=_refund_order_button_label(order),
            callback_data=f"refund_pick:{sub_id}:{order['id']}",
        )]
        for order in orders
    ]
    # Назад → карточка этой подписки (не bare manage_sub)
    rows.append(nav_row(f"manage_sub:{sub_id}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def refund_confirm_kb(
    sub_id: int,
    order_id: int,
    *,
    back_to_pick: bool = False,
) -> InlineKeyboardMarkup:
    """
    back_to_pick=True — несколько оплат: «Назад» к выбору заказа.
    False — один заказ / прямой вход: «Назад» к карточке подписки.
    """
    back = f"refund:{sub_id}" if back_to_pick else f"manage_sub:{sub_id}"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="✅ Да, запросить возврат",
            callback_data=f"refund_confirm:{sub_id}:{order_id}",
        )],
        nav_row(back),
    ])


def grant_promo_choice_kb(promo_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🔄 Продлить текущую подписку",
            callback_data=f"grant_promo:extend:{promo_id}",
        )],
        [InlineKeyboardButton(
            text="➕ Новая подписка бесплатно",
            callback_data=f"grant_promo:new:{promo_id}",
        )],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def grant_promo_extend_picker_kb(promo_id: int, subs: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=subscription_short_label(sub),
            callback_data=f"grant_promo:extend_sub:{promo_id}:{sub['id']}",
        )]
        for sub in subs
    ]
    rows.append([InlineKeyboardButton(
        text="◀️ Назад",
        callback_data=f"grant_promo:back:{promo_id}",
    )])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _days_left_label(sub: dict) -> str:
    """Возвращает строку с оставшимися днями, например '(15 дн.)' или '' если нет даты."""
    from datetime import datetime, timezone
    end_date_str = sub.get("end_date") or ""
    if not end_date_str:
        return ""
    try:
        from utils.utc import parse_utc
        end_dt = parse_utc(end_date_str)
        if end_dt is None:
            return ""
        now = datetime.now(timezone.utc)
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)
        days = max(0, int((end_dt - now).total_seconds() // 86400))
        return f" ({days} дн.)"
    except Exception:
        return ""


def extend_sub_picker_kb(
    subs: list[dict],
    *,
    plan_id: str | None = None,
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=subscription_short_label(sub) + _days_left_label(sub),
            callback_data=(
                f"purchase_extend_sub:{plan_id}:{sub['id']}"
                if plan_id
                else f"extend_sub:{sub['id']}"
            ),
        )]
        for sub in subs
    ]
    back = f"select_plan:{plan_id}" if plan_id else "manage_sub"
    rows.append(nav_row(back, back_text=BTN_BACK_TARIFFS if plan_id else BTN_BACK))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def purchase_action_kb(plan_id: str, *, can_extend: bool = True) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if can_extend:
        rows.append([InlineKeyboardButton(
            text="🔄 Продлить подписку",
            callback_data=f"purchase_extend:{plan_id}",
        )])
    rows.append([InlineKeyboardButton(
        text="➕ Купить новую",
        callback_data=f"purchase_new:{plan_id}",
    )])
    rows.append(nav_row("tariffs", back_text=BTN_BACK_TARIFFS))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sub_name_prompt_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Продолжить", callback_data="sub_name_confirm")],
        nav_row("tariffs", back_text=BTN_BACK_TARIFFS),
    ])


def no_subscription_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_TARIFFS, callback_data="tariffs")],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def expiry_reminder_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_TARIFFS, callback_data="tariffs")],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def trial_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Активировать", callback_data="trial_confirm")],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def referral_program_kb(share_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Поделиться ссылкой", url=share_url)],
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def referral_program_open_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_REFERRAL, callback_data="referral_program")],
    ])


def back_to_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")],
    ])


def fulfillment_success_kb(
    *,
    happ_url: str | None = None,
    incy_url: str | None = None,
    sub_id: int | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    client_row: list[InlineKeyboardButton] = []
    if happ_url:
        client_row.append(InlineKeyboardButton(
            text="📱 Добавить в Happ",
            url=happ_url,
        ))
    if incy_url:
        client_row.append(InlineKeyboardButton(
            text="🛡 Добавить в INCY",
            url=incy_url,
        ))
    if client_row:
        rows.append(client_row)
    if sub_id:
        rows.append([InlineKeyboardButton(
            text="🔗 Ссылка и QR",
            callback_data=f"sub_link:{sub_id}",
        )])
    rows.append([InlineKeyboardButton(
        text="📲 Как подключить подписку",
        callback_data="faq:builtin:activation",
    )])
    rows.append([InlineKeyboardButton(text=BTN_HOME, callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)