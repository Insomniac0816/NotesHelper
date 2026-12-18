"""Switching the theme quickly (task 7.6). With the app built, a switch puts the theme's
style sheet on each window and leaves the application's alone, as changing that re-polishes
every widget through a new style object (four to five times slower). While there are few
widgets (startup, tests) the application gets it, so windows made later inherit it."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel, QToolTip, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.theme_styles import STYLES, StyleName
from notes_helper.ui import themed
from notes_helper.ui.theme import DARK, build_qss, current_tokens
from notes_helper.ui.themed import THEMED_PROPERTY, app_sheet, apply_theme, style_window


@pytest.fixture(autouse=True)
def _dark(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    apply_theme(qapp, DARK)


@pytest.fixture
def built(_dark: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """As in the running app, once Dark is applied: too many widgets to change the
    application's sheet."""
    monkeypatch.setattr(themed, "CHEAP_WIDGETS", -1)


def _window(qtbot: QtBot) -> QWidget:
    window = QWidget()
    QVBoxLayout(window).addWidget(QLabel("text"))
    qtbot.addWidget(window)
    window.show()
    return window


def test_with_few_widgets_the_app_holds_the_theme(qtbot: QtBot, qapp: QApplication) -> None:
    assert qapp.styleSheet() == app_sheet(DARK)
    window = _window(qtbot)  # made after the theme: inherits it
    style_window(window)
    assert window.styleSheet() == ""
    sakura = STYLES[StyleName.SAKURA].light
    apply_theme(qapp, sakura)
    assert qapp.styleSheet() == app_sheet(sakura) and window.styleSheet() == ""


@pytest.mark.usefixtures("built")
def test_with_the_app_built_a_switch_restyles_windows_only(
    qtbot: QtBot, qapp: QApplication
) -> None:
    window = _window(qtbot)
    papermint = STYLES[StyleName.PAPERMINT].dark
    apply_theme(qapp, papermint)
    assert qapp.styleSheet() == app_sheet(DARK)  # unchanged: no app-wide re-polish
    assert window.styleSheet() == build_qss(papermint)
    assert window.property(THEMED_PROPERTY) is True
    assert current_tokens() is papermint
    tips = QToolTip.palette()  # tooltips have no window: they follow the palette
    assert tips.color(QPalette.ColorRole.ToolTipBase).name() == papermint.surface_raised
    assert tips.color(QPalette.ColorRole.ToolTipText).name() == papermint.text
    apply_theme(qapp, DARK)  # back to the theme the app holds: the window follows too
    assert window.styleSheet() == build_qss(DARK)


def test_a_cheap_switch_hands_the_theme_back_to_the_app(
    qtbot: QtBot, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = _window(qtbot)
    monkeypatch.setattr(themed, "CHEAP_WIDGETS", -1)
    apply_theme(qapp, STYLES[StyleName.KANAGAWA].dark)
    assert window.styleSheet()
    monkeypatch.undo()
    apply_theme(qapp, DARK)
    assert window.styleSheet() == "" and not window.property(THEMED_PROPERTY)


@pytest.mark.usefixtures("built")
def test_children_and_windows_with_a_sheet_of_their_own_are_left_alone(
    qtbot: QtBot, qapp: QApplication
) -> None:
    window = _window(qtbot)
    own = "QWidget { color: red; }"
    window.setStyleSheet(own)
    apply_theme(qapp, STYLES[StyleName.TERMINAL].dark)
    assert window.styleSheet() == own
    child = window.findChild(QLabel)
    assert child is not None and child.styleSheet() == ""  # it takes the window's sheet


@pytest.mark.usefixtures("built")
def test_a_window_made_after_a_switch_styles_itself(qtbot: QtBot, qapp: QApplication) -> None:
    sakura = STYLES[StyleName.SAKURA].dark
    apply_theme(qapp, sakura)  # the app still holds Dark
    window = _window(qtbot)
    style_window(window)
    assert window.styleSheet() == build_qss(sakura)
    qapp.setStyleSheet("")  # no theme applied: a window stays as it is
    other = _window(qtbot)
    style_window(other)
    assert other.styleSheet() == ""
