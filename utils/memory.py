"""Утилиты управления памятью процесса (glibc malloc_trim, THP prctl, сборка мусора)."""
from __future__ import annotations

import asyncio
import ctypes
import gc
import sys
from loguru import logger

_libc: ctypes.CDLL | None = None
_libc_loaded: bool = False


def _get_libc() -> ctypes.CDLL | None:
    """Кэширует дескриптор libc на Linux, чтобы не вызывать CDLL(None) повторно."""
    global _libc, _libc_loaded
    if _libc_loaded:
        return _libc
    _libc_loaded = True
    if sys.platform == "linux":
        try:
            _libc = ctypes.CDLL(None)
        except Exception:
            _libc = None
    return _libc


def disable_thp() -> bool:
    """
    Отключает Transparent Huge Pages (THP) для текущего процесса через prctl.
    Предотвращает раздувание фрагментированной кучи Python блоками по 2 МБ.
    """
    if sys.platform != "linux":
        return False
    try:
        libc = _get_libc()
        if libc is None:
            return False
        # PR_SET_THP_DISABLE = 41
        ret = libc.prctl(41, 1, 0, 0, 0)
        if ret == 0:
            logger.debug("THP успешно отключён для процесса (PR_SET_THP_DISABLE)")
            return True
    except Exception as e:
        logger.debug("Не удалось отключить THP через prctl: {}", e)
    return False


def trim_memory() -> None:
    """
    Принудительно собирает циклический мусор Python и возвращает
    свободные страницы фрагментированной кучи glibc операционной системе.
    """
    gc.collect()
    if sys.platform == "linux":
        try:
            libc = _get_libc()
            if libc is not None and hasattr(libc, "malloc_trim"):
                libc.malloc_trim(0)
        except Exception:
            pass


async def trim_memory_async() -> None:
    """Выполняет trim_memory в worker-потоке, не блокируя asyncio event loop."""
    await asyncio.to_thread(trim_memory)
