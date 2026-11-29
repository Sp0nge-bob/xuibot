"""Runtime-настройки бота (хранятся в SQLite, перекрывают .env)."""
import json
import re
from typing import Any, List, Optional


import time
from config.settings import settings
import db.connection as db_conn
from db.connection import get_db

SETTING_SUBSCRIPTION_INBOUNDS = "subscription_inbounds"
SETTING_START_ANNOUNCEMENT = "start_announcement"
SETTING_START_GREETING = "start_greeting"
SETTING_SYNC_DISABLED = "sync_disabled"
SETTING_BACKUP_DISABLED = "backup_disabled"
SETTING_BACKUP_INTERVAL = "backup_interval"
SETTING_BACKUP_INCLUDE_GIT = "backup_include_git"
SETTING_HAPP_CRYPTO_MODE = "happ_crypto_mode"
SETTING_TRIAL_LIMIT_IP = "trial_limit_ip"
SETTING_PAID_LIMIT_IP = "paid_limit_ip"
SETTING_TRIAL_ENABLED = "trial_enabled"
SETTING_TRIAL_DAYS = "trial_days"
SETTING_TRIAL_TRAFFIC_GB = "trial_traffic_gb"
SETTING_TRIAL_LIMIT_HWID = "trial_limit_hwid"
SETTING_TRIAL_INBOUND_IDS = "trial_inbound_ids"
SETTING_PAID_DEFAULT_TRAFFIC_GB = "paid_default_traffic_gb"
SETTING_PAID_LIMIT_HWID = "paid_limit_hwid"
SETTING_PAID_INBOUND_IDS = "paid_inbound_ids"
SETTING_PRIVACY_POLICY_URL = "privacy_policy_url"
SETTING_TERMS_OF_SERVICE_URL = "terms_of_service_url"
SETTING_REFUND_POLICY_URL = "refund_policy_url"
SETTING_PAYMENT_ADMIN_NOTIFY = "payment_admin_notify_enabled"
SETTING_TEST_MODE = "test_mode"
SETTING_BOT_LOCKDOWN = "bot_lockdown"
SETTING_BOT_LOCKDOWN_WHITELIST = "bot_lockdown_whitelist"
SETTING_EMAIL_BONUS_ENABLED = "email_bonus_enabled"
SETTING_EMAIL_BONUS_DAYS = "email_bonus_days"

_SYNC_DISABLED_TRUTHY = frozenset({"1", "true", "yes", "on"})
_SETTINGS_CACHE_TTL_SEC = 3.0
_settings_cache: dict[tuple[str, str], tuple[float, Optional[str]]] = {}


def invalidate_settings_cache(key: Optional[str] = None) -> None:
    if key is None:
        _settings_cache.clear()
        return
    db_key = str(getattr(db_conn, "DB_PATH", ""))
    _settings_cache.pop((db_key, key), None)


async def init_bot_settings():
    invalidate_settings_cache()
    async with get_db() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()
    await _sync_documents_with_env_on_startup()


async def get_setting(key: str) -> Optional[str]:
    db_key = str(getattr(db_conn, "DB_PATH", ""))
    cache_key = (db_key, key)
    now = time.monotonic()
    cached = _settings_cache.get(cache_key)
    if cached is not None and (now - cached[0]) < _SETTINGS_CACHE_TTL_SEC:
        return cached[1]
    async with get_db() as db:
        async with db.execute("SELECT value FROM bot_settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
            val = row[0] if row else None
    _settings_cache[cache_key] = (time.monotonic(), val)
    return val


async def set_setting(key: str, value: str):
    async with get_db() as db:
        await db.execute(
            """INSERT INTO bot_settings (key, value, updated_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET
                 value = excluded.value,
                 updated_at = CURRENT_TIMESTAMP""",
            (key, value),
        )
        await db.commit()
    db_key = str(getattr(db_conn, "DB_PATH", ""))
    _settings_cache[(db_key, key)] = (time.monotonic(), value)


async def delete_setting(key: str) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM bot_settings WHERE key = ?", (key,))
        await db.commit()
    db_key = str(getattr(db_conn, "DB_PATH", ""))
    _settings_cache[(db_key, key)] = (time.monotonic(), None)


def _parse_inbound_ids(raw: str) -> List[int]:
    return [int(x.strip()) for x in raw.split(",") if x.strip()]


async def get_subscription_inbound_ids_from_settings() -> List[int]:
    """Inbound IDs из bot_settings / .env — без обращения к xui_nodes."""
    stored = await get_setting(SETTING_SUBSCRIPTION_INBOUNDS)
    if stored and stored.strip():
        return _parse_inbound_ids(stored)
    return settings.subscription_inbound_ids()


async def get_subscription_inbound_ids() -> List[int]:
    """Инбаунды подписки — из bot_settings (paid/sub) или .env, без устаревшей привязки к xui_nodes."""
    stored_paid = await get_setting(SETTING_PAID_INBOUND_IDS)
    if stored_paid and stored_paid.strip():
        return _parse_inbound_ids(stored_paid)
    return await get_subscription_inbound_ids_from_settings()


async def set_subscription_inbound_ids(inbound_ids: List[int]) -> str:
    value = ",".join(str(x) for x in inbound_ids)
    await set_setting(SETTING_SUBSCRIPTION_INBOUNDS, value)
    return value


async def clear_subscription_inbound_ids_override() -> None:
    """Убрать runtime-переопределение из bot_settings."""
    await delete_setting(SETTING_SUBSCRIPTION_INBOUNDS)


async def reset_subscription_inbounds_to_env() -> str:
    """Сбросить инбаунды подписки к DEFAULT_SUBSCRIPTION_INBOUNDS из .env."""
    env_ids = settings.subscription_inbound_ids()
    await clear_subscription_inbound_ids_override()
    try:
        from db import xui_nodes as nodes_db

        primary = await nodes_db.get_primary_node()
        node_id = int((primary or {}).get("id") or 0)
        if node_id > 0:
            await nodes_db.update_node(node_id, inbound_ids=env_ids)
    except Exception:
        pass
    return ", ".join(str(x) for x in env_ids)


async def get_subscription_inbounds_display() -> str:
    ids = await get_subscription_inbound_ids()
    return ", ".join(str(x) for x in ids)


async def get_subscription_inbound_count() -> int:
    return len(await get_subscription_inbound_ids())


async def get_start_announcement() -> Optional[str]:
    """Произвольный текст новостей/акций для /start (не затрагивает системные блоки меню)."""
    raw = await get_setting(SETTING_START_ANNOUNCEMENT)
    if raw and raw.strip():
        return raw.strip()
    return None


async def set_start_announcement(text: str) -> None:
    await set_setting(SETTING_START_ANNOUNCEMENT, text.strip())


async def clear_start_announcement() -> None:
    await set_setting(SETTING_START_ANNOUNCEMENT, "")


async def get_start_greeting() -> Optional[str]:
    """Шаблон приветствия для /start. Плейсхолдеры: {name}, {username}, {username_line}."""
    raw = await get_setting(SETTING_START_GREETING)
    if raw and raw.strip():
        return raw.strip()
    return None


async def set_start_greeting(text: str) -> None:
    await set_setting(SETTING_START_GREETING, text.strip())


async def clear_start_greeting() -> None:
    await set_setting(SETTING_START_GREETING, "")


async def is_sync_disabled() -> bool:
    """
    Отладка: отключить плановый full sync (старт + раз в сутки).
    Ручная кнопка «Синхронизировать вторичные» работает всегда.
    Параметры клиентов бот меняет только на основной; вторичные тянет панель.

    Не влияет на явные операции бота: выдача/продление ключа, удаление клиента
    (remove_client_everywhere — со всех подключённых нод), disable при истечении.
    """
    raw = await get_setting(SETTING_SYNC_DISABLED)
    return (raw or "").strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_sync_disabled(disabled: bool) -> None:
    await set_setting(SETTING_SYNC_DISABLED, "1" if disabled else "0")


async def is_backup_disabled() -> bool:
    """Админка: отключить автоматическую отправку бэкапа в ЛС."""
    raw = await get_setting(SETTING_BACKUP_DISABLED)
    return (raw or "").strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_backup_disabled(disabled: bool) -> None:
    await set_setting(SETTING_BACKUP_DISABLED, "1" if disabled else "0")


async def is_backup_include_git() -> bool:
    """Включать ли .git в бэкап: из админки (если переопределено) или BACKUP_INCLUDE_GIT из .env."""
    raw = await get_setting(SETTING_BACKUP_INCLUDE_GIT)
    if raw is None or not raw.strip():
        return bool(getattr(settings, "BACKUP_INCLUDE_GIT", False))
    return raw.strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_backup_include_git(enabled: bool) -> None:
    await set_setting(SETTING_BACKUP_INCLUDE_GIT, "1" if enabled else "0")


async def is_backup_include_git_overridden() -> bool:
    raw = await get_setting(SETTING_BACKUP_INCLUDE_GIT)
    return raw is not None and bool(raw.strip())


async def clear_backup_include_git() -> None:
    async with get_db() as db:
        await db.execute(
            "DELETE FROM bot_settings WHERE key = ?",
            (SETTING_BACKUP_INCLUDE_GIT,),
        )
        await db.commit()
    invalidate_settings_cache(SETTING_BACKUP_INCLUDE_GIT)


_BACKUP_INTERVAL_RE = re.compile(
    r"^(\d+)\s*("
    r"m|min|mins|minute|minutes|"
    r"h|hr|hrs|hour|hours|"
    r"d|day|days|"
    r"w|week|weeks"
    r")$",
    re.IGNORECASE,
)
_BACKUP_UNIT_SUFFIX = {
    "m": "m", "min": "m", "mins": "m", "minute": "m", "minutes": "m",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "d": "d", "day": "d", "days": "d",
    "w": "w", "week": "w", "weeks": "w",
}
_BACKUP_MIN_MINUTES = 30
_BACKUP_MAX_MINUTES = 30 * 24 * 60


def _interval_total_minutes(amount: int, unit: str) -> int:
    if unit == "m":
        return amount
    if unit == "h":
        return amount * 60
    if unit == "d":
        return amount * 24 * 60
    if unit == "w":
        return amount * 7 * 24 * 60
    raise ValueError(unit)


def _normalize_backup_interval(value: Any) -> str | None:
    parsed = parse_backup_interval_input(str(value or ""))
    return parsed


def parse_backup_interval_input(raw: str) -> str | None:
    """
    Разбор интервала автобэкапа → нормализованная строка: 30m, 6h, 7d, 1w.
    Минимум 30m, максимум 30d.
    """
    text = (raw or "").strip().lower().replace(" ", "")
    if not text:
        return None
    match = _BACKUP_INTERVAL_RE.match(text)
    if not match:
        return None
    amount = int(match.group(1))
    if amount < 1:
        return None
    unit = _BACKUP_UNIT_SUFFIX.get(match.group(2).lower())
    if not unit:
        return None
    total = _interval_total_minutes(amount, unit)
    if total < _BACKUP_MIN_MINUTES or total > _BACKUP_MAX_MINUTES:
        return None
    return f"{amount}{unit}"


def format_backup_interval_label(interval: str) -> str:
    """30m → каждые 30 мин, 6h → каждые 6 ч."""
    match = re.match(r"^(\d+)([mhdw])$", (interval or "").strip().lower())
    if not match:
        return interval or "—"
    amount = int(match.group(1))
    unit = match.group(2)
    labels = {"m": "мин", "h": "ч", "d": "дн", "w": "нед"}
    return f"каждые {amount} {labels[unit]}"


def backup_interval_to_scheduler_kwargs(interval: str) -> dict[str, int]:
    """Строка 6h → kwargs для APScheduler interval."""
    match = re.match(r"^(\d+)([mhdw])$", interval.strip().lower())
    if not match:
        raise ValueError(f"Invalid backup interval: {interval}")
    amount = int(match.group(1))
    unit = match.group(2)
    mapping = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks"}
    return {mapping[unit]: amount}


async def get_backup_interval() -> str:
    """Интервал автобэкапа: из админки или BACKUP_INTERVAL из .env."""
    raw = await get_setting(SETTING_BACKUP_INTERVAL)
    if raw is None or not str(raw).strip():
        return _normalize_backup_interval(settings.BACKUP_INTERVAL) or "24h"
    normalized = _normalize_backup_interval(raw)
    if normalized:
        return normalized
    env_norm = _normalize_backup_interval(settings.BACKUP_INTERVAL)
    return env_norm or "24h"


async def is_backup_interval_overridden() -> bool:
    raw = await get_setting(SETTING_BACKUP_INTERVAL)
    return raw is not None and str(raw).strip() != ""


async def set_backup_interval(interval: str) -> None:
    normalized = parse_backup_interval_input(interval)
    if not normalized:
        raise ValueError(
            "Интервал от 30m до 30d. Примеры: 30m, 6h, 24h, 7d"
        )
    await set_setting(SETTING_BACKUP_INTERVAL, normalized)


async def clear_backup_interval() -> None:
    """Сбросить переопределение — снова BACKUP_INTERVAL из .env."""
    async with get_db() as db:
        await db.execute(
            "DELETE FROM bot_settings WHERE key = ?",
            (SETTING_BACKUP_INTERVAL,),
        )
        await db.commit()


async def is_payment_admin_notify_enabled() -> bool:
    """Уведомления админам об успешных оплатах (по умолчанию включены)."""
    raw = await get_setting(SETTING_PAYMENT_ADMIN_NOTIFY)
    if raw is None:
        return True
    return (raw or "").strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_payment_admin_notify_enabled(enabled: bool) -> None:
    await set_setting(SETTING_PAYMENT_ADMIN_NOTIFY, "1" if enabled else "0")


async def get_happ_crypto_mode() -> str | None:
    """Режим из админки; None — использовать HAPP_CRYPTO_MODE из .env."""
    from config.happ_crypto import HAPP_CRYPTO_MODES, normalize_happ_crypto_mode

    raw = await get_setting(SETTING_HAPP_CRYPTO_MODE)
    if raw is None or not str(raw).strip():
        return None
    mode = normalize_happ_crypto_mode(str(raw))
    if mode not in HAPP_CRYPTO_MODES:
        return None
    return mode


async def set_happ_crypto_mode(mode: str) -> str:
    from config.happ_crypto import HAPP_CRYPTO_MODES, normalize_happ_crypto_mode

    normalized = normalize_happ_crypto_mode(mode)
    if normalized not in HAPP_CRYPTO_MODES:
        raise ValueError(f"Неизвестный режим Happ crypto: {mode}")
    await set_setting(SETTING_HAPP_CRYPTO_MODE, normalized)
    return normalized


def _parse_limit_ip(raw: str | None, *, default: int) -> int:
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(0, int(str(raw).strip()))
    except ValueError:
        return default


async def get_trial_limit_ip() -> int:
    raw = await get_setting(SETTING_TRIAL_LIMIT_IP)
    if raw is None:
        return max(0, int(settings.TRIAL_LIMIT_IP))
    return _parse_limit_ip(raw, default=max(0, int(settings.TRIAL_LIMIT_IP)))


async def get_paid_limit_ip() -> int:
    raw = await get_setting(SETTING_PAID_LIMIT_IP)
    if raw is None:
        return max(0, int(settings.PAID_LIMIT_IP))
    return _parse_limit_ip(raw, default=max(0, int(settings.PAID_LIMIT_IP)))


async def set_trial_limit_ip(value: int) -> int:
    val = max(0, int(value))
    await set_setting(SETTING_TRIAL_LIMIT_IP, str(val))
    return val


async def set_paid_limit_ip(value: int) -> int:
    val = max(0, int(value))
    await set_setting(SETTING_PAID_LIMIT_IP, str(val))
    return val


async def get_limit_ip_for_email(email: str) -> int:
    from config.trial import is_trial_email
    if is_trial_email(email):
        return await get_trial_limit_ip()
    return await get_paid_limit_ip()


async def is_trial_enabled() -> bool:
    raw = await get_setting(SETTING_TRIAL_ENABLED)
    if raw is None:
        return bool(getattr(settings, "TRIAL_DEFAULT_ENABLED", True))
    return raw.strip().lower() in ("1", "true", "yes", "on")


async def set_trial_enabled(enabled: bool) -> bool:
    await set_setting(SETTING_TRIAL_ENABLED, "1" if enabled else "0")
    return enabled


async def get_trial_days() -> int:
    raw = await get_setting(SETTING_TRIAL_DAYS)
    if raw is None:
        return max(1, int(getattr(settings, "TRIAL_DEFAULT_DAYS", 3)))
    try:
        return max(1, int(raw))
    except ValueError:
        return 3


async def set_trial_days(days: int) -> int:
    val = max(1, int(days))
    await set_setting(SETTING_TRIAL_DAYS, str(val))
    return val


async def get_trial_traffic_gb() -> int:
    raw = await get_setting(SETTING_TRIAL_TRAFFIC_GB)
    if raw is None:
        return max(0, int(getattr(settings, "TRIAL_DEFAULT_TRAFFIC_GB", 15)))
    try:
        return max(0, int(raw))
    except ValueError:
        return 15


async def set_trial_traffic_gb(gb: int) -> int:
    val = max(0, int(gb))
    await set_setting(SETTING_TRIAL_TRAFFIC_GB, str(val))
    return val


async def get_trial_limit_hwid() -> int:
    raw = await get_setting(SETTING_TRIAL_LIMIT_HWID)
    if raw is None:
        return max(0, int(getattr(settings, "TRIAL_LIMIT_HWID", 3)))
    try:
        return max(0, int(raw))
    except ValueError:
        return 3


async def set_trial_limit_hwid(limit: int) -> int:
    val = max(0, int(limit))
    await set_setting(SETTING_TRIAL_LIMIT_HWID, str(val))
    return val


async def get_paid_default_traffic_gb() -> int:
    raw = await get_setting(SETTING_PAID_DEFAULT_TRAFFIC_GB)
    if raw is None:
        return max(0, int(getattr(settings, "PAID_DEFAULT_TRAFFIC_GB", 0)))
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


async def set_paid_default_traffic_gb(gb: int) -> int:
    val = max(0, int(gb))
    await set_setting(SETTING_PAID_DEFAULT_TRAFFIC_GB, str(val))
    return val


async def get_traffic_gb_for_email(email: str) -> int:
    from config.trial import is_trial_email
    if is_trial_email(email):
        return await get_trial_traffic_gb()
    return await get_paid_default_traffic_gb()


async def get_paid_limit_hwid() -> int:
    raw = await get_setting(SETTING_PAID_LIMIT_HWID)
    if raw is None:
        return max(0, int(getattr(settings, "PAID_LIMIT_HWID", 0)))
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


async def set_paid_limit_hwid(limit: int) -> int:
    val = max(0, int(limit))
    await set_setting(SETTING_PAID_LIMIT_HWID, str(val))
    return val


async def get_trial_inbound_ids() -> List[int]:
    raw = await get_setting(SETTING_TRIAL_INBOUND_IDS)
    if raw and raw.strip():
        return _parse_inbound_ids(raw)
    return await get_subscription_inbound_ids()


async def set_trial_inbound_ids(inbound_ids: List[int]) -> str:
    val = ",".join(str(x) for x in inbound_ids)
    await set_setting(SETTING_TRIAL_INBOUND_IDS, val)
    return val


async def clear_trial_inbound_ids_override() -> None:
    await delete_setting(SETTING_TRIAL_INBOUND_IDS)


async def get_paid_inbound_ids() -> List[int]:
    raw = await get_setting(SETTING_PAID_INBOUND_IDS)
    if raw and raw.strip():
        return _parse_inbound_ids(raw)
    return await get_subscription_inbound_ids()


async def set_paid_inbound_ids(inbound_ids: List[int]) -> str:
    val = ",".join(str(x) for x in inbound_ids)
    await set_setting(SETTING_PAID_INBOUND_IDS, val)
    return val


async def clear_paid_inbound_ids_override() -> None:
    await delete_setting(SETTING_PAID_INBOUND_IDS)


async def prune_phantom_inbound_ids(valid_inbound_ids: set[int]) -> dict[str, list[int]]:
    """
    Удаляет фантомные ID инбаундов (которых нет на активной панели 3x-ui)
    из настроек trial, paid, default и xui_nodes.
    Возвращает словарь со списками удалённых ID.
    """
    if not valid_inbound_ids:
        return {"paid_removed": [], "trial_removed": []}

    paid = await get_paid_inbound_ids()
    dead_paid = [x for x in paid if x not in valid_inbound_ids]
    if dead_paid:
        clean_paid = [x for x in paid if x in valid_inbound_ids]
        if clean_paid:
            await set_paid_inbound_ids(clean_paid)

    trial = await get_trial_inbound_ids()
    dead_trial = [x for x in trial if x not in valid_inbound_ids]
    if dead_trial:
        clean_trial = [x for x in trial if x in valid_inbound_ids]
        if clean_trial:
            await set_trial_inbound_ids(clean_trial)

    # Чистка runtime subscription_inbounds
    raw_sub = await get_setting(SETTING_SUBSCRIPTION_INBOUNDS)
    if raw_sub and raw_sub.strip():
        sub_ids = _parse_inbound_ids(raw_sub)
        clean_sub = [x for x in sub_ids if x in valid_inbound_ids]
        if clean_sub != sub_ids and clean_sub:
            await set_subscription_inbound_ids(clean_sub)

    # Чистка Primary ноды xui_nodes
    try:
        from db import xui_nodes as nodes_db
        primary = await nodes_db.get_primary_node()
        if primary and primary.get("id"):
            raw_node_ibs = primary.get("inbound_ids") or []
            if isinstance(raw_node_ibs, str):
                node_ibs = [int(x.strip()) for x in raw_node_ibs.split(",") if x.strip().isdigit()]
            else:
                node_ibs = [int(x) for x in raw_node_ibs if str(x).isdigit()]
            clean_node_ibs = [x for x in node_ibs if x in valid_inbound_ids]
            if clean_node_ibs != node_ibs and clean_node_ibs:
                await nodes_db.update_node(int(primary["id"]), inbound_ids=clean_node_ibs)
    except Exception:
        pass

    return {
        "paid_removed": sorted(dead_paid),
        "trial_removed": sorted(dead_trial),
    }


async def get_inbound_ids_for_email(email: str) -> List[int]:
    from config.trial import is_trial_email
    if is_trial_email(email):
        return await get_trial_inbound_ids()
    return await get_paid_inbound_ids()


async def get_limit_hwid_for_email(email: str) -> int:
    from config.trial import is_trial_email
    if is_trial_email(email):
        return await get_trial_limit_hwid()
    return await get_paid_limit_hwid()


async def _sync_documents_with_env_on_startup(env_path: Optional["Path"] = None) -> None:
    """
    При первом запуске после обновления переносит уже настроенные ссылки из БД в .env
    (в секцию «Документы и инструкции»), чтобы ничего не сбросилось.
    При последующих запусках синхронизирует БД с .env, чтобы правки в .env сразу применялись.
    """
    from pathlib import Path
    from config.legal import (
        DEFAULT_IOS_HAPP_BLOCKED_URL,
        _is_pytest_default_env,
        env_file_has_documents_section,
        get_env_privacy_policy_url,
        get_env_refund_policy_url,
        get_env_terms_of_service_url,
        migrate_documents_to_env_file,
    )

    if _is_pytest_default_env(env_path):
        return
    path = env_path or Path(".env")
    if not path.is_file():
        return

    if not env_file_has_documents_section(path):
        db_priv = (await get_setting(SETTING_PRIVACY_POLICY_URL) or "").strip()
        db_terms = (await get_setting(SETTING_TERMS_OF_SERVICE_URL) or "").strip()
        db_refund = (await get_setting(SETTING_REFUND_POLICY_URL) or "").strip()

        priv_url = db_priv or get_env_privacy_policy_url()
        terms_url = db_terms or get_env_terms_of_service_url()
        refund_url = db_refund or get_env_refund_policy_url()
        ios_url = (getattr(settings, "IOSHAPPBLOCKED", "") or "").strip() or DEFAULT_IOS_HAPP_BLOCKED_URL

        migrate_documents_to_env_file(
            privacy_url=priv_url,
            terms_url=terms_url,
            refund_url=refund_url,
            ios_happ_blocked_url=ios_url,
            env_path=path,
        )
        settings.PRIVACY_POLICY_URL = priv_url
        settings.TERMS_OF_SERVICE_URL = terms_url
        settings.REFUND_POLICY_URL = refund_url
        settings.IOSHAPPBLOCKED = ios_url

    # Очищаем устаревшие переопределения в БД при старте, чтобы правки в .env сразу действовали
    for key in (
        SETTING_PRIVACY_POLICY_URL,
        SETTING_TERMS_OF_SERVICE_URL,
        SETTING_REFUND_POLICY_URL,
    ):
        await delete_setting(key)


async def get_privacy_policy_url() -> str:
    from config.legal import get_env_privacy_policy_url

    raw = await get_setting(SETTING_PRIVACY_POLICY_URL)
    if raw and raw.strip():
        return raw.strip()
    return get_env_privacy_policy_url()


async def get_terms_of_service_url() -> str:
    from config.legal import get_env_terms_of_service_url

    raw = await get_setting(SETTING_TERMS_OF_SERVICE_URL)
    if raw and raw.strip():
        return raw.strip()
    return get_env_terms_of_service_url()


async def get_refund_policy_url() -> str:
    from config.legal import get_env_refund_policy_url

    raw = await get_setting(SETTING_REFUND_POLICY_URL)
    if raw and raw.strip():
        return raw.strip()
    return get_env_refund_policy_url()


async def set_privacy_policy_url(url: str) -> str:
    from config.legal import write_or_update_env_key

    value = url.strip()
    await set_setting(SETTING_PRIVACY_POLICY_URL, value)
    settings.PRIVACY_POLICY_URL = value
    write_or_update_env_key("PRIVACY_POLICY_URL", value)
    return value


async def set_terms_of_service_url(url: str) -> str:
    from config.legal import write_or_update_env_key

    value = url.strip()
    await set_setting(SETTING_TERMS_OF_SERVICE_URL, value)
    settings.TERMS_OF_SERVICE_URL = value
    write_or_update_env_key("TERMS_OF_SERVICE_URL", value)
    return value


async def set_refund_policy_url(url: str) -> str:
    from config.legal import write_or_update_env_key

    value = url.strip()
    await set_setting(SETTING_REFUND_POLICY_URL, value)
    settings.REFUND_POLICY_URL = value
    write_or_update_env_key("REFUND_POLICY_URL", value)
    return value


async def clear_privacy_policy_url() -> None:
    from config.legal import DEFAULT_PRIVACY_POLICY_URL, write_or_update_env_key

    await set_setting(SETTING_PRIVACY_POLICY_URL, "")
    settings.PRIVACY_POLICY_URL = DEFAULT_PRIVACY_POLICY_URL
    write_or_update_env_key("PRIVACY_POLICY_URL", DEFAULT_PRIVACY_POLICY_URL)


async def clear_terms_of_service_url() -> None:
    from config.legal import DEFAULT_TERMS_OF_SERVICE_URL, write_or_update_env_key

    await set_setting(SETTING_TERMS_OF_SERVICE_URL, "")
    settings.TERMS_OF_SERVICE_URL = DEFAULT_TERMS_OF_SERVICE_URL
    write_or_update_env_key("TERMS_OF_SERVICE_URL", DEFAULT_TERMS_OF_SERVICE_URL)


async def clear_refund_policy_url() -> None:
    from config.legal import DEFAULT_REFUND_POLICY_URL, write_or_update_env_key

    await set_setting(SETTING_REFUND_POLICY_URL, "")
    settings.REFUND_POLICY_URL = DEFAULT_REFUND_POLICY_URL
    write_or_update_env_key("REFUND_POLICY_URL", DEFAULT_REFUND_POLICY_URL)


async def is_test_mode_overridden() -> bool:
    raw = await get_setting(SETTING_TEST_MODE)
    return raw is not None and str(raw).strip() != ""


async def get_test_mode_override() -> bool | None:
    """None — использовать TEST_MODE из .env."""
    raw = await get_setting(SETTING_TEST_MODE)
    if raw is None or not str(raw).strip():
        return None
    return str(raw).strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_test_mode(enabled: bool) -> None:
    await set_setting(SETTING_TEST_MODE, "1" if enabled else "0")


async def clear_test_mode_override() -> None:
    async with get_db() as db:
        await db.execute(
            "DELETE FROM bot_settings WHERE key = ?",
            (SETTING_TEST_MODE,),
        )
        await db.commit()


async def is_bot_lockdown_enabled() -> bool:
    raw = await get_setting(SETTING_BOT_LOCKDOWN)
    return (raw or "").strip().lower() in _SYNC_DISABLED_TRUTHY


async def set_bot_lockdown_enabled(enabled: bool) -> None:
    await set_setting(SETTING_BOT_LOCKDOWN, "1" if enabled else "0")


async def get_bot_lockdown_whitelist() -> List[int]:
    raw = await get_setting(SETTING_BOT_LOCKDOWN_WHITELIST)
    if not raw or not str(raw).strip():
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    result: list[int] = []
    for item in data:
        try:
            result.append(int(item))
        except (TypeError, ValueError):
            continue
    return sorted(set(result))


async def set_bot_lockdown_whitelist(tg_ids: List[int]) -> List[int]:
    unique = sorted({int(x) for x in tg_ids})
    await set_setting(
        SETTING_BOT_LOCKDOWN_WHITELIST,
        json.dumps(unique, separators=(",", ":")),
    )
    return unique


async def get_email_bonus_enabled() -> bool:
    raw = await get_setting(SETTING_EMAIL_BONUS_ENABLED)
    if raw is None:
        return False
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


async def set_email_bonus_enabled(enabled: bool) -> None:
    await set_setting(SETTING_EMAIL_BONUS_ENABLED, "1" if enabled else "0")


async def get_email_bonus_days() -> int:
    raw = await get_setting(SETTING_EMAIL_BONUS_DAYS)
    if raw is None:
        return 3
    try:
        return max(1, int(str(raw).strip()))
    except (TypeError, ValueError):
        return 3


async def set_email_bonus_days(days: int) -> int:
    val = max(1, min(365, int(days)))
    await set_setting(SETTING_EMAIL_BONUS_DAYS, str(val))
    return val