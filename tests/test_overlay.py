"""Pop-ups over a blurred, dimmed window (ui/overlay.py)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.ui.overlay import (
    ConfirmPopup,
    NamePopup,
    PopupOverlay,
    blur,
    popup_open,
    show_popup,
)
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens

WAIT_MS = 3_000


@pytest.fixture
def window(qtbot: QtBot) -> Iterator[QWidget]:
    win = QWidget()
    win.resize(800, 600)
    layout = QVBoxLayout(win)
    behind = QPushButton("Behind")
    behind.setObjectName("behind")
    layout.addWidget(behind)
    layout.addWidget(QLineEdit())
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    yield win


def _overlay(window: QWidget) -> PopupOverlay:
    overlays = window.findChildren(PopupOverlay)
    assert overlays
    return overlays[-1]


def _wait_closed(qtbot: QtBot, window: QWidget) -> None:
    qtbot.waitUntil(lambda: not window.findChildren(PopupOverlay), timeout=WAIT_MS)


def test_blur_keeps_size_and_softens_edges(qapp: QApplication) -> None:
    sharp = QPixmap(60, 60)
    sharp.fill(QColor("#000000"))
    painter = QPainter(sharp)
    painter.fillRect(30, 0, 30, 60, QColor("#ffffff"))
    painter.end()
    soft = blur(sharp, 8, QColor("#000000")).toImage()
    assert soft.size() == sharp.size()
    middle = soft.pixelColor(30, 30).lightness()
    assert 20 < middle < 235  # the hard edge is now a gradient


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_window_behind_is_blurred_and_dimmed(
    qtbot: QtBot, qapp: QApplication, window: QWidget, tokens: ThemeTokens
) -> None:
    apply_theme(qapp, tokens)
    try:
        popup = ConfirmPopup("Delete?", "Gone for good.", "Delete")
        show_popup(window, popup)
        overlay = _overlay(window)
        assert overlay.backdrop is not None
        assert overlay.geometry() == window.rect()
        qtbot.wait(300)  # let the fade-in finish
        image = overlay.grab().toImage()
        corner = image.pixelColor(3, image.height() - 3)
        background = QColor(tokens.window_bg)
        scrim = QColor(tokens.scrim)
        alpha = tokens.scrim_opacity
        expected = [
            round(b * (1 - alpha) + s * alpha)
            for b, s in zip(
                (background.red(), background.green(), background.blue()),
                (scrim.red(), scrim.green(), scrim.blue()),
                strict=True,
            )
        ]
        got = [corner.red(), corner.green(), corner.blue()]
        assert all(abs(g - e) <= 3 for g, e in zip(got, expected, strict=True))
        popup.reject()
        _wait_closed(qtbot, window)
    finally:
        apply_theme(qapp, DARK)
        qapp.setStyleSheet("")


def test_click_on_dimmed_area_cancels(qtbot: QtBot, window: QWidget) -> None:
    popup = ConfirmPopup("Delete?", "Gone for good.", "Delete")
    show_popup(window, popup)
    assert popup_open(window)
    with qtbot.waitSignal(popup.rejected, timeout=WAIT_MS):
        QTest.mouseClick(_overlay(window), Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    _wait_closed(qtbot, window)
    assert not popup_open(window)


def test_escape_cancels_and_cancel_has_focus(qtbot: QtBot, window: QWidget) -> None:
    popup = ConfirmPopup("Delete?", "Gone for good.", "Delete")
    show_popup(window, popup)
    assert QApplication.focusWidget() is popup.cancel_button  # a stray Enter deletes nothing
    with qtbot.waitSignal(popup.rejected, timeout=WAIT_MS):
        QTest.keyClick(popup.cancel_button, Qt.Key.Key_Escape)


def test_name_popup_selects_text_and_enter_confirms(qtbot: QtBot, window: QWidget) -> None:
    popup = NamePopup("New notebook", "Untitled notebook", "Create")
    show_popup(window, popup)
    assert popup.name_edit.hasSelectedText()
    QTest.keyClicks(popup.name_edit, "Maths")
    with qtbot.waitSignal(popup.accepted, timeout=WAIT_MS):
        QTest.keyClick(popup.name_edit, Qt.Key.Key_Return)
    assert popup.name == "Maths"


def test_focus_stays_inside_the_popup(qtbot: QtBot, window: QWidget) -> None:
    popup = ConfirmPopup("Delete?", "Gone for good.", "Delete")
    show_popup(window, popup)
    behind = window.findChild(QPushButton, "behind")
    assert behind is not None
    behind.setFocus()
    focused = QApplication.focusWidget()
    assert focused is not None and popup.isAncestorOf(focused)
    popup.reject()
    _wait_closed(qtbot, window)


def test_popups_stack(qtbot: QtBot, window: QWidget) -> None:
    first = NamePopup("Rename", "A", "Rename")
    show_popup(window, first)
    second = ConfirmPopup("Sure?", "Really.", "Yes")
    show_popup(first, second)
    assert len(window.findChildren(PopupOverlay)) == 2
    second.reject()
    qtbot.waitUntil(lambda: len(window.findChildren(PopupOverlay)) == 1, timeout=WAIT_MS)
    assert QApplication.focusWidget() is first.name_edit
    first.reject()
    _wait_closed(qtbot, window)
