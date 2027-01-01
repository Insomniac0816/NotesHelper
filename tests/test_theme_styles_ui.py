"""Task 7.6 in the app: the Style tiles, the accent swatches and True black in Settings >
Appearance, driven with real input, and what each changes. The contrast of every style is
checked in ``test_theme_styles.py``."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.theme_styles import (
    ACCENTS,
    STYLES,
    AccentName,
    StyleName,
    resolve,
)
from notes_helper.ui import themed
from notes_helper.ui.settings import store
from notes_helper.ui.settings.appearance import AccentPicker, StylePicker
from notes_helper.ui.settings.controls import ToggleSwitch
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings, Theme
from notes_helper.ui.theme import DARK, LIGHT, current_tokens
from test_settings_screen import (  # noqa: F401 (fixtures)
    App,
    _confirm,
    _theme,
    _window,
)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _seeded(qtbot: QtBot, folder: Path, **values: object) -> App:
    """A window whose settings file already holds ``values`` (setting key names with
    "/" as "__"), styled once: each restyle walks every widget, so tests change the theme
    as few times as they can."""
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    for name, value in values.items():
        settings.setValue(name.replace("__", "/"), value)
    settings.sync()
    app = _window(qtbot, folder)
    app.window.apply_app_settings()
    return app


def _open(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    screen.resize(1440, 900)
    QApplication.processEvents()
    return screen


def _pickers(screen: SettingsScreen) -> tuple[StylePicker, AccentPicker]:
    return screen.appearance.style_picker, screen.appearance.accent_picker


def _click(widget: QWidget) -> None:
    widget.window().activateWindow()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def test_appearance_has_style_accent_and_true_black_under_theme(app: App) -> None:
    screen = _open(app)
    titles = [row.title for row in screen.rows("appearance")]
    assert titles[:5] == ["Theme", "Style", "Customise", "Accent", "True black"]  # 7.9
    styles, accents = _pickers(screen)
    assert list(styles.tiles) == list(StyleName)  # eight styles, two to a row
    assert styles.value is StyleName.DEFAULT and accents.value is AccentName.OWN
    assert list(accents.swatches) == list(AccentName)
    assert accents.name_label.text() == "Blue (Default's own)"


def test_clicking_a_style_applies_it_at_once_and_keeps_the_focus(app: App) -> None:
    screen = _open(app)
    styles, accents = _pickers(screen)
    tile = styles.tiles[StyleName.PAPERMINT]
    screen.page_scroll.ensureWidgetVisible(tile)
    _click(tile)
    assert app.prefs.get(store.STYLE) is StyleName.PAPERMINT
    assert current_tokens() is resolve(StyleName.PAPERMINT, AccentName.OWN, light=False)
    assert current_tokens().accent == "#8ce0c0"  # mint
    assert tile.isChecked() and tile.hasFocus()
    assert accents.name_label.text() == "Mint (Papermint's own)"
    app.prefs.set(store.THEME, Theme.LIGHT)  # the same style, light version
    assert current_tokens().accent == "#1e7b1e"  # deep forest green
    assert accents.name_label.text() == "Forest green (Papermint's own)"
    assert all(t.light for t in styles.tiles.values())  # the previews follow


def test_arrow_keys_move_between_styles_and_pick_them(app: App) -> None:
    screen = _open(app)
    styles, _ = _pickers(screen)
    first = styles.tiles[StyleName.DEFAULT]
    first.setFocus()
    QTest.keyClick(first, Qt.Key.Key_Right)
    assert app.prefs.get(store.STYLE) is StyleName.PAPERMINT
    assert styles.tiles[StyleName.PAPERMINT].hasFocus()
    QTest.keyClick(styles.tiles[StyleName.PAPERMINT], Qt.Key.Key_Down)  # two to a row
    assert app.prefs.get(store.STYLE) is StyleName.KANAGAWA
    QTest.keyClick(styles.tiles[StyleName.KANAGAWA], Qt.Key.Key_End)
    assert app.prefs.get(store.STYLE) is StyleName.HIGH_CONTRAST
    assert styles.tiles[StyleName.HIGH_CONTRAST].hasFocus()
    assert current_tokens() is STYLES[StyleName.HIGH_CONTRAST].dark


def test_a_swatch_changes_only_the_accent(qtbot: QtBot, tmp_path: Path) -> None:
    app = _seeded(qtbot, tmp_path, appearance__style="sakura")
    screen = _open(app)
    _, accents = _pickers(screen)
    before = current_tokens()
    assert before is STYLES[StyleName.SAKURA].dark
    swatch = accents.swatches[AccentName.TEAL]
    screen.page_scroll.ensureWidgetVisible(swatch)
    _click(swatch)
    assert app.prefs.get(store.ACCENT) is AccentName.TEAL
    after = current_tokens()
    assert after.accent == ACCENTS[AccentName.TEAL].dark.accent
    assert after.surface == before.surface and after.text == before.text
    assert after.highlight_yellow == before.highlight_yellow
    assert swatch.hasFocus() and accents.name_label.text() == "Teal"
    QTest.keyClick(swatch, Qt.Key.Key_Left)
    assert app.prefs.get(store.ACCENT) is AccentName.GREEN
    assert accents.swatches[AccentName.GREEN].hasFocus()
    assert current_tokens() == resolve(StyleName.SAKURA, AccentName.GREEN, light=False)


def test_system_switches_day_and_night_within_the_style(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(themed, "system_is_light", lambda: False)
    app = _seeded(qtbot, tmp_path, appearance__style="grimoire", appearance__theme="system")
    screen = _open(app)
    assert current_tokens() is STYLES[StyleName.GRIMOIRE].dark
    monkeypatch.setattr(themed, "system_is_light", lambda: True)
    app.window._on_system_scheme()
    assert current_tokens() is STYLES[StyleName.GRIMOIRE].light
    assert all(t.light for t in screen.appearance.style_picker.tiles.values())


def test_true_black_blackens_the_dark_page_only_and_survives_a_restart(
    qtbot: QtBot, tmp_path: Path
) -> None:
    app = _seeded(qtbot, tmp_path, appearance__style="citrus")
    screen = _open(app)
    switch = screen.kit.controls[store.TRUE_BLACK.key]
    assert isinstance(switch, ToggleSwitch) and not switch.isChecked()
    screen.page_scroll.ensureWidgetVisible(switch)
    _click(switch)
    assert app.prefs.get(store.TRUE_BLACK) is True and switch.hasFocus()
    assert current_tokens().surface == "#000000"
    image = app.window.grab().toImage()
    assert image.pixelColor(image.width() - 4, image.height() - 4).name() == (
        STYLES[StyleName.CITRUS].true_black.window_bg
    )
    app.prefs.sync()
    app.window.close()

    again = _window(qtbot, tmp_path, app.repo)  # a restart on the same data folder
    again.window.apply_app_settings()
    assert again.prefs.get(store.TRUE_BLACK) is True
    assert current_tokens() == resolve(
        StyleName.CITRUS, AccentName.OWN, light=False, true_black=True
    )
    again.prefs.set(store.THEME, Theme.LIGHT)  # nothing changes in Light
    assert current_tokens() is STYLES[StyleName.CITRUS].light


def test_reset_returns_to_default_style_and_accent(qtbot: QtBot, tmp_path: Path) -> None:
    app = _seeded(
        qtbot,
        tmp_path,
        appearance__style="kanagawa",
        appearance__accent="pink",
        appearance__true_black=True,
    )
    _open(app)
    assert app.prefs.get(store.STYLE) is StyleName.KANAGAWA
    popup = app.screen.ask_reset()
    assert popup is not None
    _confirm(qtbot, popup)
    assert app.prefs.get(store.STYLE) is StyleName.DEFAULT
    assert app.prefs.get(store.ACCENT) is AccentName.OWN
    assert app.prefs.get(store.TRUE_BLACK) is False
    assert current_tokens() is DARK
    assert app.screen.appearance.style_picker.value is StyleName.DEFAULT


def test_a_style_this_version_does_not_know_falls_back_to_default(tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue(store.STYLE.key, "solarized")  # from a newer version's backup
    settings.setValue(store.ACCENT.key, "chartreuse")
    prefs = AppSettings(settings)
    assert prefs.get(store.STYLE) is StyleName.DEFAULT
    assert prefs.get(store.ACCENT) is AccentName.OWN
    assert themed.tokens_for("light", prefs.get(store.STYLE), prefs.get(store.ACCENT)) is LIGHT


@pytest.mark.parametrize("gone", ["catppuccin", "tokyo_night"])
def test_a_saved_style_that_was_replaced_opens_as_default(tmp_path: Path, gone: str) -> None:
    """Task 8.31: Citrus took Catppuccin's place and Grimoire Tokyo Night's; who used one
    gets Default, with the accent kept."""
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue(store.STYLE.key, gone)
    settings.setValue(store.ACCENT.key, "mauve")
    prefs = AppSettings(settings)
    assert prefs.get(store.STYLE) is StyleName.DEFAULT
    assert prefs.get(store.ACCENT) is AccentName.MAUVE


def test_about_credits_the_colour_schemes(app: App) -> None:
    screen = _open(app)
    screen.show_category("about")
    QApplication.processEvents()
    button = screen.about.credits_button
    screen.page_scroll.ensureWidgetVisible(button)
    assert not screen.about.credits_row.details_open
    _click(button)
    assert screen.about.credits_row.details_open and button.hasFocus()
    panel = screen.about.credits_row.details
    assert panel is not None
    text = " ".join(label.text() for label in panel.findChildren(QLabel))
    for scheme in ("Rosé Pine", "Kanagawa", "Catppuccin", "Flexoki"):
        assert scheme in text
    assert "MIT License" in text


def test_about_credits_the_ideas_behind_the_flashcards(app: App) -> None:
    """Task 8.9: WordVault for Reschedule, FSRS for the dates."""
    screen = _open(app)
    screen.show_category("about")
    texts = " ".join(
        label.text() for label in screen.about.flashcard_credits_row.findChildren(QLabel)
    )
    for name in ("WordVault", "César Del Solar", "aerolith.org", "FSRS"):
        assert name in texts
    QTest.keyClicks(screen.search, "wordvault")
    assert screen.about.flashcard_credits_row in screen.finder.matches


def test_search_finds_a_style_by_name(app: App) -> None:
    screen = _open(app)
    QTest.keyClicks(screen.search, "papermint")
    assert screen.appearance.style_row in screen.finder.matches
    screen.search.clear()
    QTest.keyClicks(screen.search, "oled")
    assert screen.appearance.true_black_row in screen.finder.matches


def test_previews_click_target_is_the_tile(app: App) -> None:
    """A click anywhere on a tile picks it, the preview included."""
    screen = _open(app)
    tile = screen.appearance.style_picker.tiles[StyleName.SAKURA]
    screen.page_scroll.ensureWidgetVisible(tile)
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(40, tile.height() // 2))
    assert app.prefs.get(store.STYLE) is StyleName.SAKURA
