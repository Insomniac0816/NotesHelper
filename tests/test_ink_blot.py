"""Task 8.33: a new look is on screen fast and spreads like ink from the button picked.

The parts of the window on screen are styled first and the rest later (``ui/themed.py``),
and ``ui/ink.py`` plays the blot. Driven with real input in Settings > Appearance.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.settings_defs import Motion
from notes_helper.core.theme_styles import STYLES, AccentName, StyleName
from notes_helper.ui import ink, motion, themed
from notes_helper.ui.ink import InkBlot, InkShape
from notes_helper.ui.settings import store
from notes_helper.ui.theme import DARK, build_qss, current_tokens
from notes_helper.ui.themed import apply_theme, finish_restyle, theme_parts
from test_settings_screen import App, _window

LEFT = Qt.MouseButton.LeftButton
WAIT_MS = 30_000  # styling the rest takes 8 s or more on GitHub's Intel Mac


@pytest.fixture(autouse=True)
def _dark(qapp: QApplication) -> Iterator[None]:
    yield
    motion.finish_all()
    finish_restyle()
    apply_theme(qapp, DARK)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    app = _window(qtbot, tmp_path)
    app.window._on_rail("settings")
    QApplication.processEvents()
    return app


def _click(widget: QWidget) -> None:
    widget.window().activateWindow()
    QTest.mouseClick(widget, LEFT, pos=widget.rect().center())


def _tile(app: App, style: StyleName) -> QWidget:
    return app.screen.appearance.style_picker.tiles[style]


def _stale(app: App) -> list[QWidget]:
    return [part for part in theme_parts(app.window) if not themed._is_styled(part)]


def _playing(app: App) -> InkBlot:
    blot = ink.current(app.window)
    assert blot is not None
    return blot


# Styling what is on screen first


def test_a_switch_styles_what_is_on_screen_and_the_rest_later(qtbot: QtBot, app: App) -> None:
    _click(_tile(app, StyleName.SAKURA))
    assert current_tokens() is STYLES[StyleName.SAKURA].dark
    waiting = _stale(app)
    assert waiting and not any(themed._on_screen(part) for part in waiting)
    qtbot.waitUntil(lambda: not _stale(app), timeout=WAIT_MS)


def test_a_part_scrolled_into_view_or_opened_is_styled_at_once(app: App) -> None:
    _click(_tile(app, StyleName.PAPERMINT))
    screen = app.screen
    screen.show_category("about")
    assert not [part for part in _stale(app) if themed._on_screen(part)]
    home = app.window.notebooks_screen
    assert home is not None and home in _stale(app)
    app.window.show_notebooks()
    assert home not in _stale(app)
    assert _stale(app)  # the reader, still hidden


def test_a_hidden_window_does_not_hurry_the_open_one(app: App, qtbot: QtBot) -> None:
    others = [QWidget() for _ in range(3)]  # before and after it in Qt's list
    for other in others:
        qtbot.addWidget(other)
    _click(_tile(app, StyleName.TERMINAL))
    assert _stale(app)


def test_a_widget_added_after_a_switch_takes_the_new_theme(app: App) -> None:
    _click(_tile(app, StyleName.KANAGAWA))
    late = QWidget(app.window)
    QVBoxLayout(late).addWidget(QLabel("late"))
    late.show()
    assert late.styleSheet() == build_qss(STYLES[StyleName.KANAGAWA].dark)


def test_containers_show_the_themes_page_colour(app: App) -> None:
    _click(_tile(app, StyleName.CITRUS))
    picture = app.window.grab().toImage()
    page = app.screen.page_scroll
    spot = page.mapTo(app.window, page.rect().topRight()) * picture.devicePixelRatio()
    want = STYLES[StyleName.CITRUS].dark.window_bg
    assert picture.pixelColor(spot.x() - 30, spot.y() + 4).name() == want


# The blot


def test_the_shape_starts_at_the_button_and_covers_the_window() -> None:
    window = QRectF(0, 0, 1400, 860)
    for seed in range(40):
        shape = InkShape(QPointF(1200, 90), 1400, 860, seed)
        assert shape.path(1.0).contains(window)
        assert shape.path(0.05).contains(shape.centre)
        assert not shape.path(0.05).contains(QPointF(5, 855))
        assert all(d.distance <= 1 for d in shape.drops)


def _pick_style(app: App) -> QWidget:
    return _tile(app, StyleName.GRIMOIRE)


def _pick_theme(app: App) -> QWidget:
    control = app.screen.kit.controls[store.THEME.key]
    return control.button("light")  # type: ignore[attr-defined, no-any-return]


def _pick_accent(app: App) -> QWidget:
    return app.screen.appearance.accent_picker.swatches[list(AccentName)[3]]


@pytest.mark.parametrize("pick", [_pick_style, _pick_theme, _pick_accent])
def test_the_new_look_spreads_from_the_button_clicked(qtbot: QtBot, app: App, pick: object) -> None:
    assert callable(pick)
    button = pick(app)
    app.screen.page_scroll.ensureWidgetVisible(button)
    QApplication.processEvents()
    old = current_tokens()
    motion.set_override(Motion.FULL)
    before = app.window.grab().toImage()
    _click(button)
    blot = _playing(app)
    assert blot.spreads and current_tokens() != old
    centre = QPointF(button.mapTo(app.window, button.rect().center()))
    assert blot.shape.centre == centre
    # Until it spreads, the window still looks as it did away from the button.
    corner = blot.grab().toImage().pixelColor(4, before.height() - 4)
    assert corner == before.pixelColor(4, before.height() - 4)
    focus = QApplication.focusWidget()
    qtbot.waitUntil(lambda: ink.current(app.window) is None, timeout=WAIT_MS)
    assert focus is not None and QApplication.focusWidget() is focus
    assert focus is button or focus.isAncestorOf(button)


def test_the_parts_out_of_view_wait_for_the_blot(qtbot: QtBot, app: App) -> None:
    motion.set_override(Motion.FULL)
    _click(_tile(app, StyleName.SAKURA))
    blot = _playing(app)
    waiting = len(_stale(app))
    qtbot.waitUntil(lambda: blot.progress > 0.2, timeout=WAIT_MS)
    if ink.current(app.window) is not None:
        assert len(_stale(app)) == waiting
    qtbot.waitUntil(lambda: not _stale(app), timeout=WAIT_MS)
    assert ink.current(app.window) is None


def test_the_blot_ends_as_the_window_itself(app: App) -> None:
    motion.set_override(Motion.FULL)
    _click(_tile(app, StyleName.TERMINAL))
    blot = _playing(app)
    blot.play()
    blot.progress = 1.0
    last: QImage = blot.grab().toImage()
    blot.end()
    assert last == app.window.grab().toImage()


def test_a_key_ends_the_blot_and_acts_at_once(app: App) -> None:
    motion.set_override(Motion.FULL)
    tile = _tile(app, StyleName.PAPERMINT)
    _click(tile)
    first = _playing(app)
    first.play()
    QTest.keyClick(tile, Qt.Key.Key_Right)
    names = list(app.screen.appearance.style_picker.tiles)
    following = names[names.index(StyleName.PAPERMINT) + 1]
    assert app.prefs.get(store.STYLE) == following
    assert _playing(app) is not first  # the next one, from the tile now chosen
    assert app.screen.appearance.style_picker.tiles[following].hasFocus()


def test_a_quick_second_pick_still_holds_the_rest_back(qtbot: QtBot, app: App) -> None:
    motion.set_override(Motion.FULL)
    _click(_tile(app, StyleName.PAPERMINT))
    _click(_tile(app, StyleName.CITRUS))
    second = _playing(app)
    qtbot.wait(30)  # the first is deleted meanwhile
    if ink.current(app.window) is second:
        assert themed._restyler()._held
    qtbot.waitUntil(lambda: not _stale(app), timeout=WAIT_MS)
    assert not themed._restyler()._held


def test_reduced_crossfades_and_off_switches_at_once(app: App) -> None:
    motion.set_override(Motion.REDUCED)
    _click(_tile(app, StyleName.SAKURA))
    assert not _playing(app).spreads
    _playing(app).end()
    motion.set_override(Motion.OFF)
    _click(_tile(app, StyleName.CITRUS))
    assert ink.current(app.window) is None
    assert current_tokens() is STYLES[StyleName.CITRUS].dark


def test_a_look_not_picked_with_a_button_does_not_blot(app: App) -> None:
    motion.set_override(Motion.FULL)
    app.prefs.set(store.STYLE, StyleName.KANAGAWA)
    assert ink.current(app.window) is None
    assert current_tokens() is STYLES[StyleName.KANAGAWA].dark


def test_resizing_the_window_ends_the_blot(app: App) -> None:
    motion.set_override(Motion.FULL)
    _click(_tile(app, StyleName.SAKURA))
    _playing(app).play()
    app.window.resize(1300, 800)
    QApplication.processEvents()
    assert ink.current(app.window) is None
