"""Единый справочник проверенных официальных ссылок для скачивания Happ и INCY."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DownloadOption:
    label: str
    url: str
    note: str = ""


@dataclass(frozen=True)
class PlatformDownload:
    key: str
    label: str
    title: str
    options: tuple[DownloadOption, ...]
    note: str = ""
    button_suffix: str = ""
    ru_region_guide: bool = False


@dataclass(frozen=True)
class ClientDownloadCatalog:
    key: str
    name: str
    emoji: str
    button_label: str
    short_desc: str
    site_url: str
    site_label: str
    platforms: tuple[PlatformDownload, ...]


HAPP_SITE_URL = "https://www.happ.su/main"
HAPP_IOS_APP_STORE_URL = "https://apps.apple.com/us/app/happ-proxy-utility/id6504287215"
HAPP_ANDROID_APK_URL = "https://github.com/Happ-proxy/happ-android/releases/latest/download/Happ.apk"
HAPP_WINDOWS_X64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.x64.exe"
HAPP_WINDOWS_ARM64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/setup-Happ.arm64.exe"
HAPP_MACOS_DMG_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.macOS.universal.dmg"
HAPP_LINUX_DEB_X64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.linux.x64.deb"
HAPP_LINUX_DEB_ARM64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.linux.arm64.deb"
HAPP_LINUX_RPM_X64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.linux.x64.rpm"
HAPP_LINUX_PKG_X64_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest/download/Happ.linux.x64.pkg.tar.zst"
HAPP_LINUX_RELEASES_URL = "https://github.com/Happ-proxy/happ-desktop/releases/latest"

INCY_SITE_URL = "https://incy.cc/"
INCY_IOS_APP_STORE_URL = "https://apps.apple.com/us/app/incy/id6756943388"
INCY_ANDROID_PLAY_URL = "https://play.google.com/store/apps/details?id=llc.itdev.incy"
INCY_ANDROID_APK_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/Incy.apk"
INCY_WINDOWS_X64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-windows-setup.exe"
INCY_WINDOWS_ARM64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-windows-arm64-setup.exe"
INCY_WINDOWS_PORTABLE_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-windows-portable.zip"
INCY_MACOS_ARM64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-macos-arm64.dmg"
INCY_MACOS_INTEL_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-macos-intel.dmg"
INCY_LINUX_DEB_X64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-x64.deb"
INCY_LINUX_DEB_ARM64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-arm64.deb"
INCY_LINUX_RPM_X64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-x64.rpm"
INCY_LINUX_PKG_X64_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-x64.pkg.tar.zst"
INCY_LINUX_PORTABLE_URL = "https://github.com/INCY-DEV/incy-platforms/releases/download/latest/incy-linux-x64-portable.zip"


CLIENT_ORDER: tuple[str, ...] = ("happ", "incy")

CLIENT_DOWNLOADS: dict[str, ClientDownloadCatalog] = {
    "happ": ClientDownloadCatalog(
        key="happ",
        name="Happ",
        emoji="📱",
        button_label="📱 Happ",
        short_desc=(
            "Полнофункциональный клиент с наглядной проверкой пинга всех локаций "
            "и поддержкой протокола Happ Crypt5."
        ),
        site_url=HAPP_SITE_URL,
        site_label="happ.su",
        platforms=(
            PlatformDownload(
                key="ios",
                label="🍏 iOS",
                title="Happ для iOS (iPhone / iPad)",
                button_suffix="⚠️ РФ",
                ru_region_guide=True,
                options=(
                    DownloadOption("🍏 Скачать в App Store (Global)", HAPP_IOS_APP_STORE_URL),
                ),
                note=(
                    "⚠️ В российском App Store приложение недоступно "
                    "(требуется зарубежный регион Apple ID, например США или Казахстан)."
                ),
            ),
            PlatformDownload(
                key="android",
                label="🤖 Android",
                title="Happ для Android",
                options=(
                    DownloadOption(
                        "📦 Скачать официальный APK",
                        HAPP_ANDROID_APK_URL,
                        "Прямая сборка из официального GitHub Happ-proxy",
                    ),
                    DownloadOption("🌐 Официальный сайт happ.su", HAPP_SITE_URL),
                ),
                note=(
                    "ℹ️ В Google Play приложение сейчас недоступно "
                    "(удалено/ограничено по регионам) — устанавливайте официальный APK с GitHub."
                ),
            ),
            PlatformDownload(
                key="windows",
                label="🪟 Windows",
                title="Happ для Windows",
                options=(
                    DownloadOption(
                        "⬇️ Установщик Windows x64 (.exe)",
                        HAPP_WINDOWS_X64_URL,
                        "Для большинства ПК (Intel / AMD)",
                    ),
                    DownloadOption(
                        "⬇️ Установщик Windows ARM64 (.exe)",
                        HAPP_WINDOWS_ARM64_URL,
                        "Для ноутбуков на Snapdragon / ARM",
                    ),
                ),
                note="✅ Доступно во всех регионах без ограничений.",
            ),
            PlatformDownload(
                key="macos",
                label="💻 macOS",
                title="Happ для macOS",
                options=(
                    DownloadOption(
                        "⬇️ Скачать Universal (.dmg)",
                        HAPP_MACOS_DMG_URL,
                        "Apple Silicon + Intel, работает во всех регионах",
                    ),
                    DownloadOption(
                        "🍏 App Store (Global / не в РФ)",
                        HAPP_IOS_APP_STORE_URL,
                        "Недоступно в российском App Store",
                    ),
                ),
                note=(
                    "💡 Рекомендуем универсальный установщик .dmg с GitHub — он подходит "
                    "для Apple Silicon и Intel и не требует смены региона App Store."
                ),
            ),
            PlatformDownload(
                key="linux",
                label="🐧 Linux",
                title="Happ для Linux",
                options=(
                    DownloadOption("⬇️ Debian / Ubuntu x64 (.deb)", HAPP_LINUX_DEB_X64_URL),
                    DownloadOption("⬇️ Debian / Ubuntu ARM64 (.deb)", HAPP_LINUX_DEB_ARM64_URL),
                    DownloadOption("⬇️ Fedora / RHEL x64 (.rpm)", HAPP_LINUX_RPM_X64_URL),
                    DownloadOption("⬇️ Arch Linux x64 (.pkg.tar.zst)", HAPP_LINUX_PKG_X64_URL),
                    DownloadOption("📂 Все сборки на GitHub", HAPP_LINUX_RELEASES_URL),
                ),
                note="✅ Доступно во всех регионах без ограничений.",
            ),
        ),
    ),
    "incy": ClientDownloadCatalog(
        key="incy",
        name="INCY",
        emoji="🛡",
        button_label="🛡 INCY",
        short_desc=(
            "Быстрый и лёгкий клиент с простым интерфейсом "
            "и поддержкой протокола INCY Crypt1."
        ),
        site_url=INCY_SITE_URL,
        site_label="incy.cc",
        platforms=(
            PlatformDownload(
                key="ios",
                label="🍏 iOS",
                title="INCY для iOS (iPhone / iPad)",
                button_suffix="⚠️ РФ",
                ru_region_guide=True,
                options=(
                    DownloadOption("🍏 Скачать в App Store (Global)", INCY_IOS_APP_STORE_URL),
                ),
                note=(
                    "⚠️ В российском App Store приложение недоступно "
                    "(требуется зарубежный регион Apple ID, например США или Казахстан)."
                ),
            ),
            PlatformDownload(
                key="android",
                label="🤖 Android",
                title="INCY для Android",
                options=(
                    DownloadOption("▶️ Google Play", INCY_ANDROID_PLAY_URL),
                    DownloadOption(
                        "📦 Прямой APK (GitHub)",
                        INCY_ANDROID_APK_URL,
                        "Если Google Play недоступен",
                    ),
                ),
                note="✅ Доступно в Google Play и напрямую в виде официального APK.",
            ),
            PlatformDownload(
                key="windows",
                label="🪟 Windows",
                title="INCY для Windows",
                options=(
                    DownloadOption(
                        "⬇️ Установщик Windows x64 (.exe)",
                        INCY_WINDOWS_X64_URL,
                        "Для большинства ПК (Intel / AMD)",
                    ),
                    DownloadOption(
                        "⬇️ Установщик Windows ARM64 (.exe)",
                        INCY_WINDOWS_ARM64_URL,
                        "Для устройств на Snapdragon / ARM",
                    ),
                    DownloadOption(
                        "📦 Portable x64 (.zip)",
                        INCY_WINDOWS_PORTABLE_URL,
                        "Без установки",
                    ),
                ),
                note="✅ Доступно во всех регионах без ограничений.",
            ),
            PlatformDownload(
                key="macos",
                label="💻 macOS",
                title="INCY для macOS",
                options=(
                    DownloadOption("⬇️ Apple Silicon M1–M4 (.dmg)", INCY_MACOS_ARM64_URL),
                    DownloadOption("⬇️ Intel Mac (.dmg)", INCY_MACOS_INTEL_URL),
                ),
                note="✅ Прямые официальные .dmg-образы с GitHub, смена региона App Store не требуется.",
            ),
            PlatformDownload(
                key="linux",
                label="🐧 Linux",
                title="INCY для Linux",
                options=(
                    DownloadOption("⬇️ Debian / Ubuntu x64 (.deb)", INCY_LINUX_DEB_X64_URL),
                    DownloadOption("⬇️ Debian / Ubuntu ARM64 (.deb)", INCY_LINUX_DEB_ARM64_URL),
                    DownloadOption("⬇️ Fedora / RHEL x64 (.rpm)", INCY_LINUX_RPM_X64_URL),
                    DownloadOption("⬇️ Arch Linux x64 (.pkg.tar.zst)", INCY_LINUX_PKG_X64_URL),
                    DownloadOption("📦 Portable x64 (.zip)", INCY_LINUX_PORTABLE_URL),
                ),
                note="✅ Доступно во всех регионах без ограничений.",
            ),
        ),
    ),
}


def get_client_catalog(client_key: str) -> Optional[ClientDownloadCatalog]:
    return CLIENT_DOWNLOADS.get((client_key or "").strip().lower())


def get_platform_download(
    client_key: str,
    platform_key: str,
) -> Optional[tuple[ClientDownloadCatalog, PlatformDownload]]:
    catalog = get_client_catalog(client_key)
    if catalog is None:
        return None
    target = (platform_key or "").strip().lower()
    for plat in catalog.platforms:
        if plat.key == target:
            return catalog, plat
    return None
