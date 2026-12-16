"""The taskbar's fallback icon is the logo, not Windows' blank default (``set_fallback_icon``)."""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import set_fallback_icon

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows taskbar matter")

GCLP_HICON = -14
GCLP_HICONSM = -34
IDI_APPLICATION = 32512


def _class_icon(window: QWidget, index: int) -> int:
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetClassLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetClassLongPtrW.restype = ctypes.c_ssize_t
    return int(user32.GetClassLongPtrW(int(window.winId()), index))


def _default_icon() -> int:
    import ctypes

    user32 = ctypes.windll.user32
    user32.LoadIconW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.LoadIconW.restype = ctypes.c_void_p
    return int(user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION)) or 0)


def test_the_window_class_icons_become_the_logo_before_the_window_shows(qtbot: QtBot) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    assert set_fallback_icon(window)
    assert not window.isVisible()
    default = _default_icon()
    for index in (GCLP_HICON, GCLP_HICONSM):
        handle = _class_icon(window, index)
        assert handle != 0
        assert handle != default


def test_a_later_top_level_window_shares_the_logo(qtbot: QtBot) -> None:
    first, later = QWidget(), QWidget()
    qtbot.addWidget(first)
    qtbot.addWidget(later)
    set_fallback_icon(first)
    assert _class_icon(later, GCLP_HICON) == _class_icon(first, GCLP_HICON)
