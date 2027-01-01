"""Task 7.9 in the app, with real input: the Customise row and pop-up of Settings >
Appearance, the colour pop-up, a notebook card's Colour, and the restyled pop-ups. The
contrast of every colour is checked in ``test_customise.py``."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.customise import (
    MAX_OPACITY,
    PANEL_SWATCHES,
    Customisation,
    Slot,
    Tint,
    max_opacity,
)
from notes_helper.core.theme_styles import StyleName, contrast, readability_problems
from notes_helper.ui.colour_menu import ColourMenu
from notes_helper.ui.overlay import PopupOverlay, popup_open
from notes_helper.ui.settings import store
from notes_helper.ui.settings.customise import CustomisePopup, base_tokens
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.theme import DARK, current_tokens
from notes_helper.ui.theme.qss import build_qss
from test_settings_screen import (  # noqa: F401 (fixtures)
    App,
    _theme,
    _window,
)

WAIT_MS = 3000
BLUE = PANEL_SWATCHES[0].colour


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _click(widget: QWidget) -> None:
    window = widget.window()
    if window.windowType() != Qt.WindowType.Popup:  # a pop-up is never activated
        window.activateWindow()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def _settings(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    QApplication.processEvents()
    return screen


def _open_customise(qtbot: QtBot, app: App) -> CustomisePopup:
    screen = _settings(app)
    screen.appearance.customise_row.ensurePolished()
    screen.page_scroll.ensureWidgetVisible(screen.appearance.customise_button)
    _click(screen.appearance.customise_button)
    overlays = app.window.findChildren(PopupOverlay)
    assert overlays
    popup = overlays[-1].popup
    assert isinstance(popup, CustomisePopup)
    qtbot.waitUntil(lambda: popup.chips[Slot.RAIL].hasFocus(), timeout=WAIT_MS)
    return popup


def _menu(qtbot: QtBot, popup: CustomisePopup, slot: Slot) -> ColourMenu:
    _click(popup.chips[slot])
    menu = popup.menu
    assert menu is not None
    qtbot.waitUntil(menu.isVisible, timeout=WAIT_MS)
    return menu


def _wait_closed(qtbot: QtBot, app: App) -> None:
    qtbot.waitUntil(lambda: not popup_open(app.window), timeout=WAIT_MS)


def test_customise_sits_between_style_and_accent(app: App) -> None:
    screen = _settings(app)
    titles = [row.title for row in screen.rows("appearance")]
    assert titles.index("Customise") == titles.index("Style") + 1
    assert titles.index("Accent") == titles.index("Customise") + 1
    text = screen.appearance.customise_row.description_label.text()
    assert text == "Your own panel and text colours on top of Default."


def test_a_panel_colour_is_kept_on_done_and_styles_the_app(qtbot: QtBot, app: App) -> None:
    popup = _open_customise(qtbot, app)
    menu = _menu(qtbot, popup, Slot.SIDEBAR)
    _click(menu.dots[0])  # Blue
    qtbot.waitUntil(lambda: popup.menu is None, timeout=WAIT_MS)
    assert popup.chips[Slot.SIDEBAR].hasFocus()  # back on the chip it opened from
    assert popup.choice.tint(Slot.SIDEBAR) == Tint(BLUE, 30)
    assert popup.value_labels[Slot.SIDEBAR].text() == "Blue"
    assert popup.reset_buttons[Slot.SIDEBAR].isEnabled()
    assert popup.preview.tokens.panel("sidebar") is not None
    assert current_tokens().panel("sidebar") is None  # nothing changes before Done
    _click(popup.done_button)
    _wait_closed(qtbot, app)
    assert app.prefs.get(store.PANELS[Slot.SIDEBAR].colour) == BLUE
    qtbot.waitUntil(lambda: current_tokens().panel("sidebar") is not None, timeout=WAIT_MS)
    assert app.screen.appearance.customise_button.hasFocus()
    assert app.screen.appearance.customise_row.description_label.text().endswith("1 change.")


def test_cancel_keeps_everything_as_it_was(qtbot: QtBot, app: App) -> None:
    popup = _open_customise(qtbot, app)
    _click(popup.text_dots[2])  # a text colour
    assert popup.choice.text
    _click(popup.cancel_button)
    _wait_closed(qtbot, app)
    assert app.prefs.customisation() == Customisation()
    assert current_tokens() is DARK


def test_the_opacity_stops_where_text_would_get_hard_to_read(qtbot: QtBot, app: App) -> None:
    app.prefs.set_customisation(Customisation().with_tint(Slot.PAGE, Tint(BLUE, 20)))
    popup = _open_customise(qtbot, app)
    slider = popup.sliders[Slot.PAGE]
    cap = max_opacity(DARK, Slot.PAGE, BLUE)
    assert cap < MAX_OPACITY and slider.cap == cap
    slider.setFocus()
    QTest.keyClick(slider, Qt.Key.Key_End)
    assert slider.value() == cap and slider.hasFocus()
    assert popup.choice.tint(Slot.PAGE) == Tint(BLUE, cap)
    assert popup.percent_labels[Slot.PAGE].text() == f"{cap} %"


def test_reset_a_panel_and_reset_to_style_defaults(qtbot: QtBot, app: App) -> None:
    choice = (
        Customisation(text="#f3ead8")
        .with_tint(Slot.SIDEBAR, Tint(BLUE, 20))
        .with_tint(Slot.TOOLBARS, Tint(BLUE, 20))
    )
    app.prefs.set_customisation(choice)
    popup = _open_customise(qtbot, app)
    assert popup.choice == choice
    _click(popup.reset_buttons[Slot.SIDEBAR])
    assert popup.choice.tint(Slot.SIDEBAR) is None
    assert popup.choice.tint(Slot.TOOLBARS) is not None  # the others stay
    assert popup.chips[Slot.SIDEBAR].hasFocus()  # the Reset is now off: focus on the chip
    assert not popup.reset_buttons[Slot.SIDEBAR].isEnabled()
    _click(popup.reset_all_button)
    assert popup.choice == Customisation()
    assert popup.done_button.hasFocus()
    _click(popup.done_button)
    _wait_closed(qtbot, app)
    assert app.prefs.customisation() == Customisation()


def test_settings_reset_to_defaults_clears_customise(qtbot: QtBot, app: App) -> None:
    app.prefs.set_customisation(Customisation(text="#f3ead8").with_tint(Slot.PDF, Tint(BLUE)))
    app.prefs.reset()
    assert app.prefs.customisation() == Customisation()


def test_hard_to_read_text_colours_are_greyed_out(qtbot: QtBot, app: App) -> None:
    popup = _open_customise(qtbot, app)
    offered = [dot for dot in popup.text_dots if dot.isEnabled()]
    assert popup.text_dots[0] in offered  # the style's own, always
    for dot in popup.text_dots[1:]:
        assert dot.isEnabled() == (popup.text_reason(dot.colour) is None)
    popup.ask_colour = lambda _start, _title: "#3a3a3a"  # too dark on Dark
    _click(popup.custom_text_button)
    assert popup.choice.text and popup.choice.text != "#3a3a3a"
    assert "adjusted" in popup.notice.text() and popup.notice.isVisible()
    assert popup.custom_text_button.hasFocus()
    assert contrast(popup.choice.text, DARK.surface) >= 4.5


def test_the_colour_pop_up_works_from_the_keyboard(qtbot: QtBot, app: App) -> None:
    popup = _open_customise(qtbot, app)
    chip = popup.chips[Slot.PDF]
    chip.setFocus()
    QTest.keyClick(chip, Qt.Key.Key_Space)
    menu = popup.menu
    assert menu is not None
    qtbot.waitUntil(lambda: menu.dots[0].hasFocus(), timeout=WAIT_MS)
    QTest.keyClick(menu, Qt.Key.Key_Right)
    assert menu.dots[1].hasFocus() and menu.name_label.text() == "Teal"
    QTest.keyClick(menu, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: popup.menu is None, timeout=WAIT_MS)
    assert popup.choice.tint(Slot.PDF) == Tint(PANEL_SWATCHES[1].colour, 30)
    assert chip.hasFocus()


def test_overrides_follow_a_switch_of_style(qtbot: QtBot, app: App) -> None:
    app.prefs.set_customisation(Customisation().with_tint(Slot.SIDEBAR, Tint(BLUE, 20)))
    qtbot.waitUntil(lambda: current_tokens().panel("sidebar") is not None, timeout=WAIT_MS)
    app.prefs.set(store.STYLE, StyleName.PAPERMINT)
    tokens = current_tokens()
    assert tokens.name.startswith("papermint") and tokens.panel("sidebar") is not None
    assert tokens.surface == base_tokens(app.prefs).surface


def test_a_tinted_panel_is_in_the_style_sheet() -> None:
    from notes_helper.core.customise import customise

    tinted = customise(DARK, Customisation().with_tint(Slot.SIDEBAR, Tint(BLUE, 20))).tokens
    sheet = build_qss(tinted)
    assert f"QFrame#chapterSidebar {{\n    background-color: {tinted.panel('sidebar')};" in sheet
    assert "QFrame#chapterSidebar {\n    background-color" not in build_qss(DARK)


def test_menus_and_combo_lists_are_drawn_on_readable_theme_colours() -> None:
    """The restyled pop-ups take the theme's colours: text, muted text and the hovered
    row read on them (7.6's check covers each style)."""
    assert f"QMenu {{\n    background-color: {DARK.surface};" in build_qss(DARK)
    sheet = build_qss(DARK)
    assert f"QComboBox QAbstractItemView {{\n    background-color: {DARK.surface};" in sheet
    assert f"QToolTip {{\n    background-color: {DARK.surface_raised};" in sheet
    for colour in (DARK.text, DARK.text_muted, DARK.danger):
        assert contrast(colour, DARK.surface) >= 4.5
    assert contrast(DARK.text, DARK.accent_soft) >= 4.5
    assert readability_problems(DARK) == []


def test_a_card_colour_from_its_menu(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Computer")
    screen = app.window.notebooks_screen
    assert screen is not None
    app.window.show_notebooks()
    screen.reload()
    card = screen.card(book.id)
    assert card is not None and card.tint_colour() is None
    _click(card.menu_button)
    menu = card.menu
    assert menu is not None
    _click(menu.buttons["colour"])
    colours = screen.colour_menu
    assert colours is not None
    qtbot.waitUntil(colours.isVisible, timeout=WAIT_MS)
    _click(colours.dots[0])
    qtbot.waitUntil(lambda: screen.colour_menu is None, timeout=WAIT_MS)
    stored = app.repo.get_notebook(book.id)
    assert stored is not None and stored.card_colour == BLUE
    card = screen.card(book.id)
    assert card is not None and card.tint_colour() is not None
    qtbot.waitUntil(card.hasFocus, timeout=WAIT_MS)  # back on the card
    # Style's own clears it.
    _click(card.menu_button)
    assert card.menu is not None
    _click(card.menu.buttons["colour"])
    colours = screen.colour_menu
    assert colours is not None
    qtbot.waitUntil(colours.isVisible, timeout=WAIT_MS)
    _click(colours.own_button)
    qtbot.waitUntil(lambda: screen.colour_menu is None, timeout=WAIT_MS)
    stored = app.repo.get_notebook(book.id)
    assert stored is not None and stored.card_colour is None


def test_a_custom_card_colour_is_kept_readable(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Computer")
    screen = app.window.notebooks_screen
    assert screen is not None
    app.window.show_notebooks()
    screen.reload()
    screen.ask_colour = lambda _start, _title: "#ffffff"  # light: tints only a little
    menu = screen.choose_colour(book.id)
    assert menu is not None
    qtbot.waitUntil(menu.isVisible, timeout=WAIT_MS)
    _click(menu.custom_button)
    qtbot.waitUntil(lambda: screen.colour_menu is None, timeout=WAIT_MS)
    stored = app.repo.get_notebook(book.id)
    assert stored is not None and stored.card_colour is not None
    card = screen.card(book.id)
    assert card is not None
    body = card.tint_colour()
    assert body is not None and contrast(DARK.text_muted, body) >= 4.5


def test_custom_asks_for_a_colour_only_after_the_pop_up_has_closed(qtbot: QtBot, app: App) -> None:
    """Custom… opens a dialog of its own: it must not run inside the colour pop-up's
    close (that froze the app)."""
    popup = _open_customise(qtbot, app)
    menu = _menu(qtbot, popup, Slot.SIDEBAR)
    open_menus: list[bool] = []

    def ask(_start: str, _title: str) -> str | None:
        open_menus.append(any(m.isVisible() for m in app.window.findChildren(ColourMenu)))
        return "#ff00ff"

    popup.ask_colour = ask
    _click(menu.custom_button)
    qtbot.waitUntil(lambda: bool(open_menus), timeout=WAIT_MS)
    assert open_menus == [False]
    assert popup.choice.tint(Slot.SIDEBAR) is not None
    assert popup.chips[Slot.SIDEBAR].hasFocus()


def test_the_side_rail_can_be_coloured(qtbot: QtBot, app: App) -> None:
    popup = _open_customise(qtbot, app)
    assert popup.value_labels[Slot.RAIL].text() == "Style's own"
    menu = _menu(qtbot, popup, Slot.RAIL)
    _click(menu.dots[0])
    qtbot.waitUntil(lambda: popup.menu is None, timeout=WAIT_MS)
    assert popup.chips[Slot.RAIL].hasFocus()
    _click(popup.done_button)
    _wait_closed(qtbot, app)
    qtbot.waitUntil(lambda: current_tokens().panel("rail") is not None, timeout=WAIT_MS)
    rail = current_tokens().panel("rail")
    assert f"QFrame#sideRail {{\n    background-color: {rail};" in build_qss(current_tokens())
