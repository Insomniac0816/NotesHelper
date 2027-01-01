"""Task 7.19 in the app: Import theme… in Settings > Appearance > Style, the ⋮ menu on a
tile (Rename…, Export…, Remove), and an imported style with Light, Dark, System, accents
and True black, driven with real input. The mapping and contrast fixes are tested in
``test_theme_import.py``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import load_styles
from notes_helper.core.theme_styles import (
    AccentName,
    StyleName,
    imported_styles,
    resolve,
    style_of,
)
from notes_helper.db.themes import ThemeStore
from notes_helper.ui import themed
from notes_helper.ui.more_menu import MoreMenu
from notes_helper.ui.overlay import ConfirmPopup, MessagePopup, NamePopup
from notes_helper.ui.settings import store
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import Theme
from notes_helper.ui.settings.theme_choice import ThemeChoicePopup
from notes_helper.ui.theme import current_tokens
from test_settings_screen import (  # noqa: F401 (fixtures)
    App,
    _theme,
    _window,
)

THEMES = Path(__file__).resolve().parents[1] / "fixtures" / "themes"


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _open(app: App) -> SettingsScreen:
    app.window._on_rail("settings")
    screen = app.screen
    screen.resize(1440, 900)
    QApplication.processEvents()
    return screen


def _click(widget: QWidget) -> None:
    widget.window().activateWindow()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())


def _pick_file(monkeypatch: pytest.MonkeyPatch, screen: SettingsScreen, path: Path | str) -> None:
    monkeypatch.setattr(screen.appearance, "_ask_theme_file", lambda _start: str(path))


def _popup[P: QWidget](screen: SettingsScreen, kind: type[P], name: str) -> P:
    found = screen.window().findChild(kind, name)
    assert isinstance(found, kind), f"no {name}"
    return found


def _import(app: App, monkeypatch: pytest.MonkeyPatch, file: str) -> SettingsScreen:
    """Import ``file`` from the fixtures with a click on Import theme…, and close the
    report with OK."""
    screen = _open(app)
    _pick_file(monkeypatch, screen, THEMES / file)
    tile = screen.appearance.style_picker.import_tile
    screen.page_scroll.ensureWidgetVisible(tile)
    _click(tile)
    report = _popup(screen, MessagePopup, "themeImportedPopup")
    _click(report.confirm_button)
    QApplication.processEvents()
    return screen


def test_import_tile_comes_after_the_styles(app: App) -> None:
    screen = _open(app)
    picker = screen.appearance.style_picker
    assert list(picker.tiles) == list(StyleName)
    layout = picker.layout()
    assert layout is not None
    assert layout.indexOf(picker.import_tile) == len(StyleName)  # last
    assert picker.import_tile.accessibleName() == "Import theme…"


def test_importing_a_theme_makes_it_the_style_and_reports_the_fixes(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = _open(app)
    _pick_file(monkeypatch, screen, THEMES / "harbour-light.json")
    picker = screen.appearance.style_picker
    screen.page_scroll.ensureWidgetVisible(picker.import_tile)
    _click(picker.import_tile)
    report = _popup(screen, MessagePopup, "themeImportedPopup")
    text = report.message_label.text()
    assert "no dark version, so it comes from Default" in text
    assert "Muted text: #9aa3ad →" in text  # what was changed, and from what
    _click(report.confirm_button)
    QApplication.processEvents()
    name = "imported-harbour-light"
    assert app.prefs.get(store.STYLE) == name
    assert [s.name for s in imported_styles()] == [name]
    tile = picker.tiles[name]
    assert tile.isChecked() and tile.hasFocus()  # the focus on the new tile
    assert tile.credit_text() == "From harbour-light.json · by Notes Helper sample · MIT"
    assert list(picker.tiles)[-1] == name
    assert current_tokens() is resolve(name, AccentName.OWN, light=False)
    assert (app.folder / "themes" / f"{name}.json").is_file()
    assert screen.appearance.accent_picker.name_label.text() == "Accent (Harbour Light's own)"


def test_arrow_keys_reach_import_without_opening_it_and_enter_opens_it(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.window.setMinimumWidth(1400)  # two styles to a row, also on a smaller screen
    screen = _open(app)
    picker = screen.appearance.style_picker
    assert picker.columns == 2
    asked: list[str] = []

    def ask(start: str) -> str:
        asked.append(start)
        return ""  # cancelled

    monkeypatch.setattr(screen.appearance, "_ask_theme_file", ask)
    last = picker.tiles[StyleName.HIGH_CONTRAST]
    last.setFocus()
    QTest.keyClick(last, Qt.Key.Key_Down)  # eight styles: Import is below Terminal's row
    assert not picker.import_tile.hasFocus()
    terminal = picker.tiles[StyleName.TERMINAL]
    terminal.setFocus()
    QTest.keyClick(terminal, Qt.Key.Key_Down)
    assert picker.import_tile.hasFocus() and asked == []
    assert app.prefs.get(store.STYLE) is StyleName.DEFAULT  # reaching it picks nothing
    QTest.keyClick(picker.import_tile, Qt.Key.Key_Return)
    assert len(asked) == 1 and picker.import_tile.hasFocus()  # cancelled: focus stays
    QTest.keyClick(picker.import_tile, Qt.Key.Key_Up)
    assert terminal.hasFocus() and app.prefs.get(store.STYLE) is StyleName.TERMINAL


def test_a_file_that_cannot_be_read_says_so_and_adds_nothing(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bad = tmp_path / "notes.json"
    bad.write_text('{"hello": "world"}', encoding="utf-8")
    screen = _open(app)
    _pick_file(monkeypatch, screen, bad)
    picker = screen.appearance.style_picker
    screen.page_scroll.ensureWidgetVisible(picker.import_tile)
    _click(picker.import_tile)
    error = _popup(screen, MessagePopup, "themeErrorPopup")
    assert "not a theme the app knows" in error.message_label.text()
    _click(error.confirm_button)
    QApplication.processEvents()
    assert imported_styles() == () and list(picker.tiles) == list(StyleName)
    assert app.prefs.get(store.STYLE) is StyleName.DEFAULT
    assert picker.import_tile.hasFocus()
    assert not (app.folder / "themes").exists() or not any((app.folder / "themes").iterdir())


def test_imported_style_works_in_light_dark_system_with_accents_and_true_black(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    _import(app, monkeypatch, "ember.yaml")
    name = "imported-ember"
    style = style_of(name)
    assert current_tokens() is style.dark
    app.prefs.set(store.ACCENT, AccentName.TEAL)
    assert current_tokens() == resolve(name, AccentName.TEAL, light=False)
    assert current_tokens().surface == style.dark.surface
    app.prefs.set(store.TRUE_BLACK, True)
    assert current_tokens().surface == "#000000"
    app.prefs.set(store.THEME, Theme.LIGHT)  # from the closest built-in style
    assert current_tokens() == resolve(name, AccentName.TEAL, light=True)
    assert current_tokens().surface == style.light.surface
    monkeypatch.setattr(themed, "system_is_light", lambda: False)
    app.prefs.set(store.THEME, Theme.SYSTEM)
    assert current_tokens() == resolve(name, AccentName.TEAL, light=False, true_black=True)


def test_menu_has_export_on_built_in_and_rename_export_remove_on_imported(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = _import(app, monkeypatch, "moss.json")
    picker = screen.appearance.style_picker
    default = picker.tiles[StyleName.DEFAULT]
    default.setFocus()
    QTest.keyClick(default, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    menu = picker.menu
    assert isinstance(menu, MoreMenu) and list(menu.buttons) == ["export"]
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert picker.menu is None and default.hasFocus()  # back on the tile
    moss = picker.tiles["imported-moss"]
    _click(moss.menu_button)
    menu = picker.menu
    assert isinstance(menu, MoreMenu) and list(menu.buttons) == ["rename", "export", "remove"]
    menu.close()


def test_rename_from_the_menu_keeps_the_style_and_survives_a_restart(
    qtbot: QtBot, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = _import(app, monkeypatch, "ember.yaml")
    picker = screen.appearance.style_picker
    tile = picker.tiles["imported-ember"]
    tile.setFocus()
    QTest.keyClick(tile, Qt.Key.Key_Menu)
    menu = picker.menu
    assert menu is not None
    _click(menu.buttons["rename"])
    popup = _popup(screen, NamePopup, "renameStylePopup")
    popup.name_edit.selectAll()
    QTest.keyClicks(popup.name_edit, "Campfire")
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert tile.style_.label == "Campfire"
    # The window's focus: Windows may take the test window out of the foreground after the
    # menu closes, and hasFocus() is then False even with the focus on the tile.
    assert screen.window().focusWidget() is tile
    assert app.prefs.get(store.STYLE) == "imported-ember"  # the name stays
    assert screen.appearance.accent_picker.name_label.text() == "Accent (Campfire's own)"
    app.prefs.sync()
    app.window.hide()  # the restart below opens a new window on the same folder

    again = _window(qtbot, app.folder, app.repo)  # a restart on the same data folder
    load_styles(again.folder, again.prefs)
    again.window.apply_app_settings()
    assert style_of("imported-ember").label == "Campfire"
    assert current_tokens() == style_of("imported-ember").dark


def test_removing_the_style_in_use_falls_back_to_default(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen = _import(app, monkeypatch, "lagoon-base24.yaml")
    picker = screen.appearance.style_picker
    name = "imported-lagoon"
    picker.tiles[name].setFocus()
    QTest.keyClick(picker.tiles[name], Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert picker.menu is not None
    _click(picker.menu.buttons["remove"])
    confirm = _popup(screen, ConfirmPopup, "removeStylePopup")
    assert confirm.cancel_button.hasFocus()  # a stray Enter removes nothing
    _click(confirm.confirm_button)
    QApplication.processEvents()
    assert name not in picker.tiles and imported_styles() == ()
    assert app.prefs.get(store.STYLE) is StyleName.DEFAULT
    assert current_tokens() is resolve(StyleName.DEFAULT, AccentName.OWN, light=False)
    assert picker.tiles[StyleName.HIGH_CONTRAST].hasFocus()  # the tile before it
    assert not (app.folder / "themes" / f"{name}.json").exists()


def test_export_writes_a_style_that_imports_again(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    screen = _open(app)
    picker = screen.appearance.style_picker
    target = tmp_path / "out" / "my kanagawa"
    target.parent.mkdir()
    monkeypatch.setattr(screen.appearance, "_ask_export_path", lambda _start: str(target))
    tile = picker.tiles[StyleName.KANAGAWA]
    tile.setFocus()
    QTest.keyClick(tile, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert picker.menu is not None
    _click(picker.menu.buttons["export"])
    written = target.with_name("my kanagawa.json")
    data = json.loads(written.read_text(encoding="utf-8"))
    assert data["label"] == "Kanagawa" and data["based_on"]["scheme"] == "Kanagawa"
    assert tile.hasFocus()
    assert "Exported Kanagawa to" in screen.appearance.style_row.description_label.text()
    _pick_file(monkeypatch, screen, written)
    _click(picker.import_tile)
    report = _popup(screen, MessagePopup, "themeImportedPopup")
    assert "read well as they are" in report.message_label.text()  # nothing to fix
    imported = style_of("imported-kanagawa")
    assert imported.dark.colours() == style_of(StyleName.KANAGAWA).dark.colours()


def test_imported_styles_load_at_start_from_the_data_folder(qtbot: QtBot, tmp_path: Path) -> None:
    style = ThemeStore(tmp_path).import_file(THEMES / "moss.json", []).style
    app = _window(qtbot, tmp_path)
    app.prefs.set(store.STYLE, style.name)
    load_styles(tmp_path, app.prefs)
    app.window.apply_app_settings()
    screen = _open(app)
    assert style.name in screen.appearance.style_picker.tiles
    assert screen.appearance.style_picker.value == style.name
    assert current_tokens() == style_of(style.name).dark


def test_picking_an_extensions_package_json_asks_which_theme(
    app: App, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ext = tmp_path / "ext"
    (ext / "themes").mkdir(parents=True)
    for name, colour in (("night", "#101418"), ("storm", "#24283b")):
        theme = {"type": "dark", "colors": {"editor.background": colour,
                                            "editor.foreground": "#c0caf5"}}  # fmt: skip
        (ext / "themes" / f"{name}.json").write_text(json.dumps(theme), encoding="utf-8")
    package = {
        "displayName": "Tokyo Pack",
        "contributes": {
            "themes": [
                {"label": "Tokyo Night", "uiTheme": "vs-dark", "path": "./themes/night.json"},
                {"label": "Tokyo Storm", "uiTheme": "vs-dark", "path": "./themes/storm.json"},
            ]
        },
    }
    (ext / "package.json").write_text(json.dumps(package), encoding="utf-8")
    screen = _open(app)
    _pick_file(monkeypatch, screen, ext / "package.json")
    picker = screen.appearance.style_picker
    screen.page_scroll.ensureWidgetVisible(picker.import_tile)
    _click(picker.import_tile)
    choice = _popup(screen, ThemeChoicePopup, "themeChoicePopup")
    items = [choice.list.item(i).text() for i in range(choice.list.count())]
    assert items == ["Tokyo Night  ·  Dark", "Tokyo Storm  ·  Dark"]
    assert choice.list.hasFocus() or screen.window().focusWidget() is choice.list
    QTest.keyClick(choice.list, Qt.Key.Key_Down)
    QTest.keyClick(choice.list, Qt.Key.Key_Return)
    QApplication.processEvents()
    report = _popup(screen, MessagePopup, "themeImportedPopup")
    _click(report.confirm_button)
    QApplication.processEvents()
    style = style_of("imported-tokyo-storm")
    assert style.label == "Tokyo Storm" and style.dark.surface == "#24283b"
    assert app.prefs.get(store.STYLE) == style.name
    assert screen.window().focusWidget() is picker.tiles[style.name]
