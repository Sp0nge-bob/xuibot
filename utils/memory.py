"""Утилиты управления памятью процесса (glibc malloc_trim, THP prctl, сборка мусора)."""
from __future__ import annotations

import ctypes
import gc
import sys
from loguru import logger


def disable_thp() -> bool:
    """
    Отключает Transparent Huge Pages (THP) для текущего процесса через prctl.
    Предотвращает раздувание фрагментированной кучи Python блоками по 2 МБ.
    """
    if sys.platform != "linux":
        return False
    try:
        libc = ctypes.CDLL(None)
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
            libc = ctypes.CDLL(None)
            if hasattr(libc, "malloc_trim"):
                libc.malloc_trim(0)
        except Exception:
            pass
