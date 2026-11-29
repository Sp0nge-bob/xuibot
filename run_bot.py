import os

# Ограничиваем арены glibc (предотвращает фрагментацию 8 потоков)
os.environ.setdefault("MALLOC_ARENA_MAX", "2")

from config.logging_setup import init_logging
from utils.memory import disable_thp

init_logging("bot")
disable_thp()

"""
Запуск Telegram-бота (polling) — отдельный процесс от webhook.

Продакшен (два процесса):
    python app.py        # FastAPI + webhook Platega
    python run_bot.py    # Telegram polling + планировщик

Локальная разработка — то же самое. Одна команда (два процесса):
    python run_all.py

Монолит в одном процессе: START_BOT_IN_WEBAPP=true в .env, затем python app.py
"""
import asyncio

from bot.shutdown import ensure_shutdown_complete, install_shutdown_handlers
from db.database import init_db


async def _main() -> None:
    from config.settings import warn_unsafe_runtime_config
    from services.crypto import validate_encryption_config

    validate_encryption_config()
    warn_unsafe_runtime_config()
    install_shutdown_handlers()
    await init_db()
    from bot import start_bot

    try:
        await start_bot()
    except RuntimeError as e:
        from loguru import logger
        logger.critical("Критическая ошибка при запуске бота: {}", e)
        print(f"\n{e}")
        return
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    except AttributeError as e:
        if "'_abort'" in str(e):
            from loguru import logger
            logger.debug("SSL abort cleanup during shutdown: {}", e)
        else:
            from loguru import logger
            logger.exception("Непредвиденная ошибка в start_bot: {}", e)
        return
    except Exception as e:
        from loguru import logger
        logger.exception("Непредвиденная ошибка в start_bot: {}", e)
        return
    finally:
        await ensure_shutdown_complete(reason="run_bot")


if __name__ == "__main__":
    print("Starting Telegram bot (polling)...")
    try:
        asyncio.run(_main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nBot stopped.")
    except RuntimeError as e:
        print(f"\n{e}")
