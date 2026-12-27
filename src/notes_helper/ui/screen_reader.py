"""Whether a screen reader is running (task 9.10): the open note then makes all its rows, as a
screen reader finds only those that are widgets.

Qt says when any program has asked about the window's contents. On Windows many do that are no
screen reader (input methods, password managers, touch keyboards), and a long note must not be
slowed down for them, so there the screen readers' own signs are read too: NVDA and JAWS set a
system flag, and Narrator, which does not, keeps a value in the registry.
"""

from __future__ import annotations

import sys
from typing import Final

from PySide6.QtGui import QAccessible

SPI_GETSCREENREADER: Final = 0x0046
NARRATOR_KEY: Final = r"Software\Microsoft\Narrator\NoRoam"


def flag_set() -> bool:
    """Windows: a screen reader said that it is running."""
    if sys.platform != "win32":
        return False
    import ctypes

    on = ctypes.c_int(0)
    asked = ctypes.windll.user32.SystemParametersInfoW(SPI_GETSCREENREADER, 0, ctypes.byref(on), 0)
    return bool(asked) and bool(on.value)


def narrator_on() -> bool:
    """Windows: Narrator is running."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, NARRATOR_KEY) as key:
            return bool(winreg.QueryValueEx(key, "RunningState")[0])
    except OSError:  # it was never started here
        return False


def listening() -> bool:
    """A screen reader is running and has found the app."""
    if not QAccessible.isActive():
        return False
    return sys.platform != "win32" or flag_set() or narrator_on()
