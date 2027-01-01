"""Task 7.7: the brush on Home opens Settings at Appearance > Theme, and leaving Settings
comes back to Home with the focus on the brush. Driven with real input."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.theme_styles import AccentName, StyleName, contrast, resolve
from notes_helper.db import Repository, connect
from notes_helper.ui.icons import NAMES
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.settings.page_kit import APPEARANCE
from notes_helper.ui.settings.screen import SCROLL_MARGIN, SettingsScreen
from notes_helper.ui.side_rail import SETTINGS
from notes_helper.ui.themed import apply_theme

CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(win)
    win.resize(1400, 860)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(win.isActiveWindow)
    return win


def _home(window: MainWindow) -> NotebooksScreen:
    home = window.notebooks_screen
    assert home is not None
    return home


def _settings(window: MainWindow) -> SettingsScreen:
    page = window.current_page()
    assert isinstance(page, SettingsScreen)
    return page


def _click(widget: QWidget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def _assert_at_theme(window: MainWindow) -> None:
    """Settings is shown at Appearance with Theme at the top of the page, and the focus on
    Appearance in the list."""
    settings = _settings(window)
    assert settings.in_view == (APPEARANCE, 0)
    assert settings.category == APPEARANCE
    theme = settings.sections(APPEARANCE)[0]
    top = theme.mapTo(settings.page_scroll.viewport(), QPoint(0, 0)).y()
    assert 0 <= top <= SCROLL_MARGIN
    assert QApplication.focusWidget() is settings.category_buttons[APPEARANCE]


# The button


def test_the_brush_sits_between_sort_and_new(window: MainWindow) -> None:
    home = _home(window)
    brush = home.appearance_button
    assert "brush" in NAMES
    assert brush.toolTip() == "Appearance" and brush.accessibleName() == "Appearance"
    assert not brush.icon().isNull()
    assert brush.size() == home.sort_button.size()
    sort, new = home.sort_button.geometry(), home.new_button.geometry()
    assert sort.right() < brush.geometry().left() < brush.geometry().right() < new.left()
    assert brush.geometry().center().y() == sort.center().y()
    assert brush.focusPolicy() & Qt.FocusPolicy.TabFocus  # reachable with Tab
    home.sort_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(home.sort_button, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is brush  # Sort, then the brush, then New


@pytest.mark.parametrize("light", [False, True], ids=["dark", "light"])
@pytest.mark.parametrize("style", list(StyleName))
def test_the_brush_is_drawn_in_the_style_colours(
    qtbot: QtBot, tmp_path: Path, qapp: QApplication, style: StyleName, light: bool
) -> None:
    """In every style, Light and Dark: the round button has no fill of its own (task 9.30)
    and the brush is in the text colour, readable on the window, under the mouse and in focus."""
    tokens = resolve(style, AccentName.OWN, light=light)
    apply_theme(qapp, tokens)
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    home = NotebooksScreen(repo, tmp_path, settings=settings)
    qtbot.addWidget(home)
    home.resize(1200, 700)
    home.show()
    qtbot.waitExposed(home)
    home.search.setFocus()  # not on the brush: no focus colour
    QApplication.processEvents()
    page = home.grab().toImage()
    ratio = page.devicePixelRatio()
    at = home.appearance_button.mapTo(home, QPoint(0, 0)) * ratio
    size = home.appearance_button.size() * ratio
    image = page.copy(QRect(at, size))

    def pixel(x: float, y: float) -> QColor:
        return image.pixelColor(int(x * ratio), int(y * ratio))

    background = pixel(24, 4)  # inside the circle, above the brush
    assert background.name() == QColor(tokens.window_bg).name()
    ink = QColor(tokens.text)
    inked = sum(
        1
        for x in range(image.width())
        for y in range(image.height())
        if _close(image.pixelColor(x, y), ink)
    )
    assert inked > 20 * ratio * ratio  # the brush is drawn, in the text colour
    assert contrast(tokens.text, tokens.window_bg) >= 3
    assert contrast(tokens.text, tokens.surface_raised) >= 3
    assert contrast(tokens.text, tokens.accent_soft) >= 3


def _close(a: QColor, b: QColor) -> bool:
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue())) < 24


# Opening Settings at Appearance > Theme


def _by_mouse(window: MainWindow) -> None:
    _click(_home(window).appearance_button)


def _by_enter(window: MainWindow) -> None:
    brush = _home(window).appearance_button
    brush.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(brush, Qt.Key.Key_Return)


def _by_space(window: MainWindow) -> None:
    brush = _home(window).appearance_button
    brush.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(brush, Qt.Key.Key_Space)


OPENERS: dict[str, Callable[[MainWindow], None]] = {
    "mouse": _by_mouse,
    "enter": _by_enter,
    "space": _by_space,
}


@pytest.mark.parametrize("opener", list(OPENERS))
def test_the_brush_opens_settings_at_theme(window: MainWindow, opener: str) -> None:
    OPENERS[opener](window)
    _assert_at_theme(window)
    rail = window.side_rail
    assert rail is not None and rail.button(SETTINGS).isChecked()


def test_the_brush_goes_to_theme_wherever_settings_was_left(window: MainWindow) -> None:
    window.open_settings()
    settings = _settings(window)
    settings.show_category("about")  # far down the page
    settings.search.setText("wallpaper")  # and a search left typed
    window.leave_settings()
    assert window.current_page() is window.notebooks_screen
    _by_mouse(window)
    assert settings.search.text() == ""
    _assert_at_theme(window)


# Back to the brush


def _close_button(window: MainWindow) -> None:
    _click(_settings(window).close_button)


def _esc(window: MainWindow) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, Qt.Key.Key_Escape)


def _settings_key(window: MainWindow) -> None:
    QTest.keyClick(window, Qt.Key.Key_Comma, CTRL)


def _rail_icon(window: MainWindow) -> None:
    rail = window.side_rail
    assert rail is not None
    _click(rail.button(SETTINGS))


CLOSERS: dict[str, Callable[[MainWindow], None]] = {
    "close button": _close_button,
    "esc": _esc,
    "settings key": _settings_key,
    "rail icon": _rail_icon,
}


@pytest.mark.parametrize("closer", list(CLOSERS))
@pytest.mark.parametrize("opener", ["mouse", "enter"])
def test_leaving_settings_puts_the_focus_back_on_the_brush(
    window: MainWindow, opener: str, closer: str
) -> None:
    OPENERS[opener](window)
    _assert_at_theme(window)
    CLOSERS[closer](window)
    assert window.current_page() is window.notebooks_screen
    assert QApplication.focusWidget() is _home(window).appearance_button
    QTest.keyClick(_home(window).appearance_button, Qt.Key.Key_Space)  # and again at once
    _assert_at_theme(window)


def test_settings_opened_another_way_from_home_still_goes_back_as_before(
    window: MainWindow,
) -> None:
    home = _home(window)
    home.search.setFocus(Qt.FocusReason.OtherFocusReason)
    _settings_key(window)
    _close_button(window)
    assert QApplication.focusWidget() is home.search
