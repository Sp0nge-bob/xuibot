"""Тексты сообщений после успешной выдачи подписки."""
from __future__ import annotations

from ui.theme import screen

# Лимит Telegram для caption у фото
TELEGRAM_PHOTO_CAPTION_MAX = 1024


def sub_link_needs_separate_message(sub_link: str | None) -> bool:
    """happ://crypt* и incy://crypt* выносятся в отдельное сообщение для удобного копирования."""
    if not sub_link:
        return False
    if sub_link.startswith(("happ://crypt", "incy://crypt")):
        return True
    return len(sub_link) > 350


def sub_link_caption_lines(sub_link: str | None) -> list[str]:
    if not sub_link:
        return []
    if sub_link_needs_separate_message(sub_link):
        return ["", "🔗 <b>Ссылка на подписку</b> — в следующем сообщении 👇"]
    return ["", "🔗 <b>Ссылка на подписку:</b>", f"<code>{sub_link}</code>"]


def sub_link_standalone_message(sub_link: str | None) -> str | None:
    if not sub_link or not sub_link_needs_separate_message(sub_link):
        return None
    return (
        "🔗 <b>Скопируйте ссылку</b> (или отсканируйте QR выше):\n\n"
        f"<code>{sub_link}</code>"
    )


def panel_sync_notice_text(inbound_count: int) -> str:
    return (
        "⏳ <i>Синхронизация на серверах может занять пару минут. "
        "Обновите подписку через 2 минуты, чтобы увидеть все серверы. "
        f"Серверов в подписке: <b>{inbound_count}</b></i>"
    )


def qr_and_sync_footer(inbound_count: int) -> str:
    """Общий блок под QR: подсказка + синхронизация (платная и пробная подписка)."""
    return "\n".join([
        "",
        "Выберите удобный клиент ниже или нажмите «🔗 Ссылка и QR».",
        "",
        panel_sync_notice_text(inbound_count),
    ])


from config.legal import DEFAULT_IOS_HAPP_BLOCKED_URL as IOS_REGION_GUIDE_URL


def get_ios_happ_blocked_url() -> str:
    """
    Возвращает ссылку на инструкцию по установке Happ на iOS (из ioshappblocked в .env).
    Если переменная не указана или пустая — возвращает '', и бот не упоминает блокировку Happ в РФ.
    """
    from config.legal import get_env_ios_happ_blocked_url

    return get_env_ios_happ_blocked_url()


def happ_setup_body() -> str:
    """Пошаговая инструкция для клиента Happ со скриншотами."""
    ios_url = get_ios_happ_blocked_url()
    if ios_url:
        ios_line = f'   • iOS (недоступен в РФ): <a href="{ios_url}">инструкция по смене региона App Store</a>\n'
    else:
        ios_line = '   • iOS: <a href="https://apps.apple.com/app/happ-proxy-utility/id6504287215">App Store</a>\n'
    return "\n".join([
        "Для подключения через <b>Happ</b> выполните шаги ниже.\n"
        "На скриншотах отмечены нужные кнопки 👇",
        "",
        "1️⃣ Нажмите кнопку <b>«📱 Добавить в Happ»</b> в карточке подписки "
        "или скопируйте ключ Happ через <b>«🔗 QR и инструкция»</b>",
        "",
        "2️⃣ Установите приложение <b>Happ</b>\n"
        '   • Android: <a href="https://github.com/Happ-proxy/happ-android/releases/latest/download/Happ.apk">Скачать APK</a> (или на <a href="https://www.happ.su">happ.su</a>)\n'
        f"{ios_line}"
        '   • Windows: <a href="https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.x64.exe">Установщик Windows (.exe)</a>\n'
        '   • macOS: <a href="https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.macOS.universal.dmg">Скачать .dmg</a>',
        "",
        "3️⃣ Запустите Happ",
        "",
        "4️⃣ Нажмите <b>«+»</b> → <b>«Вставить из буфера обмена»</b>\n"
        "   или отсканируйте присланный <b>QR-код</b>",
        "",
        "5️⃣ Если подключение не работает — обновите настройки:\n"
        "   🔴 кнопка под <b>красной стрелкой</b> на скриншоте",
        "",
        "   Проверка соединения на всех серверах:\n"
        "   🟡 кнопка под <b>жёлтой стрелкой</b> на скриншоте",
    ])


def incy_setup_body() -> str:
    """Пошаговая инструкция для клиента INCY."""
    ios_url = get_ios_happ_blocked_url()
    if ios_url:
        ios_line = f'   • iOS (недоступен в РФ): <a href="{ios_url}">инструкция по смене региона App Store</a>'
    else:
        ios_line = '   • iOS: <a href="https://apps.apple.com/app/incy/id6756943388">App Store</a>'
    return "\n".join([
        "<b>INCY</b> — современный клиент для всех платформ (iOS, Android, Windows, Mac, Linux).\n",
        "1️⃣ <b>Установите приложение INCY:</b>",
        f"{ios_line}",
        '   • Android: <a href="https://play.google.com/store/apps/details?id=llc.itdev.incy">Google Play</a> или <a href="https://github.com/INCY-DEV/incy-platforms/releases/download/latest/Incy.apk">прямой APK</a>',
        '   • Windows: <a href="https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-windows-setup.exe">Установщик Windows (.exe)</a>',
        '   • macOS: <a href="https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-macos-arm64.dmg">Скачать .dmg</a>',
        '   • Linux: <a href="https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-x64.deb">Скачать .deb</a>',
        '   • Все платформы: <a href="https://incy.cc">incy.cc</a>',
        "",
        "2️⃣ <b>Добавьте подписку в 1 клик:</b>",
        "   Нажмите кнопку <b>«🛡 Добавить в INCY»</b> в карточке вашей подписки — "
        "приложение откроется и предложит подтвердить импорт.",
        "",
        "3️⃣ <b>Или добавьте вручную по ключу / QR-коду:</b>",
        "   Нажмите <b>«🔗 QR и инструкция»</b> → выберите <b>«🛡 INCY»</b>, "
        "скопируйте защищённый ключ <code>incy://crypt1/...</code> (или отсканируйте QR-код) "
        "и вставьте его в приложении INCY.",
    ])


def activation_setup_body() -> str:
    """Обзорная инструкция по выбору клиента (Happ или INCY) — для FAQ и кнопки подключения."""
    ios_url = get_ios_happ_blocked_url()
    happ_desc = (
        "Полнофункциональный клиент с наглядной проверкой пинга всех локаций "
        "и протоколом Happ Crypt5 (Android, Windows, macOS, Linux, iOS)."
    )
    incy_desc = (
        "Быстрый и лёгкий клиент с простым интерфейсом "
        "и протоколом INCY Crypt1 (Android, Windows, macOS, Linux, iOS)."
    )
    if ios_url:
        ios_note = (
            f'\n🍏 <i>На iPhone оба приложения требуют смены региона App Store — '
            f'<a href="{ios_url}">инструкция по смене региона</a>.</i>'
        )
        happ_desc += ios_note
        incy_desc += ios_note

    return "\n".join([
        "Выберите удобное приложение для подключения вашей подписки:\n",
        "📱 <b>Приложение Happ (Crypt5)</b>",
        happ_desc,
        "",
        "🛡 <b>Приложение INCY (Crypt1)</b>",
        incy_desc,
        "",
        "👇 <b>Выберите клиент ниже, чтобы открыть подробную инструкцию:</b>",
    ])


def happ_setup_text() -> str:
    return screen(
        "📱 <b>Инструкция по подключению: Happ</b>",
        happ_setup_body(),
    )


def incy_setup_text() -> str:
    return screen(
        "🛡 <b>Инструкция по подключению: INCY</b>",
        incy_setup_body(),
    )


def activation_setup_text() -> str:
    return screen(
        "📲 <b>Как подключить подписку</b>",
        activation_setup_body(),
    )