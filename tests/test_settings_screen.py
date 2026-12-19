"""The Settings screen and what its settings change (task 5.2).

Follows the task's "Done when" list: Light theme, persistence, the reading layout, Autosave
and drafts, delete confirmations, the shortcut table, Escape leaving the rows, Reset to
defaults, missing files, wallpapers (per place, Opacity and Dim, animation, focus point,
readability) and Play animations.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QWidget
from pytestqt.qtbot import QtBot

from animated_images import animated_gif
from notes_helper.app import apply_theme
from notes_helper.core.theme_styles import GLASS_ALPHA
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.animation import animations_enabled, fill_source, set_animations_enabled
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.node_row import COMPACT_LEADING, ImageRow, NodeRow, Outline
from notes_helper.ui.reader.note_view import NARROW_WIDTH
from notes_helper.ui.reader.page_preview import PDF_MISSING_MESSAGE
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import SegmentedControl, ToggleSwitch
from notes_helper.ui.settings.screen import (
    CATEGORIES,
    FIXED_KEYS_TIP,
    FOLDER_MISSING_TEXT,
    NO_FOLDER_TEXT,
    SettingsScreen,
)
from notes_helper.ui.settings.store import AppSettings, ExportFolder, Place, Theme
from notes_helper.ui.settings.wallpaper import WallpaperGallery, paint_wallpaper, window_shape
from notes_helper.ui.shortcuts import (
    SHORTCUTS,
    bound_names,
    key_caps,
    shown_forms,
    tip_keys,
    tip_text,
)
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens, build_qss, current_tokens
from screen_fit import needs_window
from test_reader_screen import _lecture

WAIT_MS = 3000
CACHE = "Cache is another form of internal memory"
REFERS = "Refers to whether memory is internal or external"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    set_animations_enabled(True)
    yield
    # Each of these walks every widget: skip them when nothing changed.
    if current_tokens() is not DARK:
        apply_theme(qapp, DARK)
    qapp.setStyleSheet("")
    set_animations_enabled(True)
    if any(shortcuts.is_custom(s.name) for s in SHORTCUTS):
        shortcuts.set_custom({})  # recorded keys are app-wide


@dataclass
class App:
    repo: Repository
    folder: Path
    settings: QSettings
    prefs: AppSettings
    window: MainWindow

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        return self.window.reader

    @property
    def screen(self) -> SettingsScreen:
        assert self.window.settings_screen is not None
        return self.window.settings_screen


def _window(qtbot: QtBot, folder: Path, repo: Repository | None = None) -> App:
    db_path = folder / "library.db"
    repo = repo or Repository(connect(db_path))
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    prefs = AppSettings(settings)
    window = MainWindow(
        ImportScreen(repo, db_path, folder, prefs=prefs),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
        prefs=prefs,
    )
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)  # not left for later tests
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    return App(repo, folder, settings, prefs, window)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _open_lecture(app: App) -> dict[str, int]:
    book = app.repo.create_notebook("General Notes")
    ids = _lecture(app.repo, book.id)
    app.window.open_notebook(book.id, ids["note"])
    return ids


def _row(app: App, node_id: int) -> NodeRow:
    row = app.reader.note_view.row(node_id)
    assert row is not None
    return row


def _click(row: NodeRow) -> None:
    rect = row.outline_rect()
    QTest.mouseClick(
        row,
        Qt.MouseButton.LeftButton,
        pos=QPoint(round(rect.center().x()), round(rect.center().y())),
    )


def _confirm(qtbot: QtBot, widget: object) -> None:
    assert isinstance(widget, ConfirmPopup)
    widget.confirm_button.click()


# The screen


def test_categories_in_the_left_column_and_reset_at_the_bottom(app: App) -> None:
    app.window._on_rail("settings")
    screen = app.screen
    assert app.window.current_page() is screen
    assert [b.key for b in screen.category_buttons.values()] == [c[0] for c in CATEGORIES]
    assert screen.category == "appearance"
    for key, *_ in CATEGORIES:
        screen.show_category(key)
        assert screen.category == key  # marked in the list even near the page's end
        assert screen.category_buttons[key].isChecked()
        assert screen.rows(key), f"{key} has no settings"
    # Reset to defaults sits under the list, never scrolled away with it.
    assert screen.nav.isAncestorOf(screen.reset_button)
    assert not screen.nav.list_scroll.isAncestorOf(screen.reset_button)


class _WindowWatch(QObject):
    """Notes every window shown, even one that closes again at once."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            self.shown.append(type(watched).__name__)
        return False


def test_building_the_screen_opens_no_stray_windows(qapp: QApplication, tmp_path: Path) -> None:
    """A widget shown before it has a parent opens as a window of its own: at startup
    that flashes on screen, even though it closes again once the widget is placed."""
    watch = _WindowWatch()
    qapp.installEventFilter(watch)
    try:
        screen = SettingsScreen(AppSettings(), tmp_path)
    finally:
        qapp.removeEventFilter(watch)
    screen.deleteLater()
    assert watch.shown == []


def test_up_and_down_move_between_categories(app: App) -> None:
    app.window._on_rail("settings")
    screen = app.screen
    screen.category_buttons["appearance"].setFocus()
    QTest.keyClick(screen.category_buttons["appearance"], Qt.Key.Key_Down)
    assert screen.category == "wallpaper"
    assert screen.category_buttons["wallpaper"].hasFocus()
    QTest.keyClick(screen.category_buttons["wallpaper"], Qt.Key.Key_Up)
    assert screen.category == "appearance"


def test_controls_write_their_settings_and_persist(qtbot: QtBot, tmp_path: Path) -> None:
    app = _window(qtbot, tmp_path)
    app.window._on_rail("settings")
    screen = app.screen
    switch = screen.controls[store.AUTOSAVE.key]
    assert isinstance(switch, ToggleSwitch) and switch.isChecked()
    switch.click()
    width = screen.controls[store.READER_WIDTH.key]
    assert isinstance(width, SegmentedControl)
    width.button("narrow").click()
    app.prefs.sync()

    again = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    assert again.get(store.AUTOSAVE) is False
    assert again.get(store.READER_WIDTH) is store.ReaderWidth.NARROW


def test_clicking_a_row_toggles_its_switch(app: App) -> None:
    app.window._on_rail("settings")
    screen = app.screen
    screen.show_category("editor")
    row = next(r for r in screen.rows("editor") if r.title == "Show block handles")
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
    assert app.prefs.get(store.DRAG_HANDLES) is False


def test_reset_to_defaults_asks_then_restores_every_setting(qtbot: QtBot, app: App) -> None:
    app.window._on_rail("settings")
    app.prefs.set(store.TEXT_SIZE, 22)
    app.prefs.set(store.CONFIRM_DELETE, False)
    app.prefs.set(store.THEME, Theme.LIGHT)
    app.prefs.set_wallpaper_file(Place.HOME, "x.png", (0.1, 0.2))
    popup = app.screen.ask_reset()
    assert popup is not None
    _confirm(qtbot, popup)
    assert all(app.prefs.is_default(s) for s in store.ALL_SETTINGS)
    switch = app.screen.controls[store.CONFIRM_DELETE.key]
    assert isinstance(switch, ToggleSwitch) and switch.isChecked()  # the controls follow
    assert current_tokens() is DARK


# Light theme


def _contrast(a: str, b: str) -> float:
    def luminance(colour: str) -> float:
        parts = [QColor(colour).redF(), QColor(colour).greenF(), QColor(colour).blueF()]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_theme_setting_restyles_the_app_at_once(qtbot: QtBot, app: App) -> None:
    _open_lecture(app)
    app.prefs.set(store.THEME, Theme.LIGHT)
    assert current_tokens() is LIGHT
    image = app.window.grab().toImage()
    assert image.pixelColor(image.width() - 4, image.height() - 4).name() == LIGHT.window_bg
    assert app.reader.edit_button.property("themedIcon") == "edit|text|20"
    app.prefs.set(store.THEME, Theme.DARK)
    assert current_tokens() is DARK


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_text_is_readable_on_every_surface(tokens: ThemeTokens) -> None:
    for background in (tokens.window_bg, tokens.surface, tokens.surface_sunken):
        assert _contrast(tokens.text, background) >= 7.0
        assert _contrast(tokens.text_muted, background) >= 4.5
    assert _contrast(tokens.accent, tokens.surface) >= 4.5  # section labels, links
    assert _contrast(tokens.on_accent, tokens.accent) >= 4.5  # the toggle knob, buttons


# Reading layout


def test_text_size_width_and_spacing_change_an_open_note_at_once(app: App) -> None:
    needs_window(app.window, 1400, 800)
    ids = _open_lecture(app)
    view = app.reader.note_view
    row = _row(app, ids[CACHE])
    before = row.text_font.pixelSize()
    app.prefs.set(store.TEXT_SIZE, 22)
    assert row.text_font.pixelSize() > before and view.text_size == 22

    wide = view.page_width()
    app.prefs.set(store.READER_WIDTH, store.ReaderWidth.NARROW)
    assert view.narrow and view.page_width() <= NARROW_WIDTH < wide

    tall = row.heightForWidth(300)
    app.prefs.set(store.LINE_SPACING, store.LineSpacing.COMPACT)
    assert row.line_spacing == COMPACT_LEADING
    assert row.heightForWidth(300) < tall


def test_page_tags_follow_the_setting(app: App) -> None:
    book = app.repo.create_notebook("General Notes")
    ids = _lecture(app.repo, book.id)
    app.repo.update_note(ids["note"], source_pdf=f"notes/{ids['note']}/source.pdf")
    app.window.open_notebook(book.id, ids["note"])
    view = app.reader.note_view
    row = next(r for r in view.rows() if isinstance(r, NodeRow) and r.page_tag())
    assert not row.tag_visible()  # on hover, by default
    app.prefs.set(store.PAGE_TAGS, store.PageTags.ALWAYS)
    assert row.tag_visible()
    app.prefs.set(store.PAGE_TAGS, store.PageTags.NEVER)
    row.setFocus()
    assert not row.tag_visible() and row.page is not None  # Enter still opens the page


def test_open_at_first_chapter_and_expanded_notes(app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    reader.state.set_scroll(ids["note"], ids[CACHE], 0)
    reader.state.set_collapsed(ids["note"], {ids[REFERS]})
    app.prefs.set(store.OPEN_AT, store.OpenAt.FIRST_CHAPTER)
    app.prefs.set(store.REMEMBER_COLLAPSED, False)
    app.window.show_notebooks()
    app.window.open_notebook(app.repo.list_notebooks()[0].id, ids["note"])
    assert reader.note_view.collapsed == set()
    assert reader.note_view.verticalScrollBar().value() == 0


def test_open_at_first_chapter_opens_the_first_note(app: App) -> None:
    ids = _open_lecture(app)
    book = app.repo.list_notebooks()[0]
    later = _lecture(app.repo, book.id)["note"]
    app.window.open_notebook(book.id, later)
    app.window.show_notebooks()
    app.window.open_notebook(book.id)
    assert app.reader.note_id == later  # where I left off, by default
    app.prefs.set(store.OPEN_AT, store.OpenAt.FIRST_CHAPTER)
    app.window.show_notebooks()
    app.window.open_notebook(book.id)
    assert app.reader.note_id == ids["note"]


def test_sidebar_start_state_applies_when_a_notebook_opens(app: App) -> None:
    _open_lecture(app)
    reader = app.reader
    app.prefs.set(store.SIDEBAR_START, store.SidebarStart.COLLAPSED)
    app.window.show_notebooks()
    app.window.open_notebook(app.repo.list_notebooks()[0].id)
    assert not reader.sidebar.is_open


# Editor settings


def test_with_autosave_off_a_crash_still_recovers_the_draft(qtbot: QtBot, tmp_path: Path) -> None:
    app = _window(qtbot, tmp_path)
    app.prefs.set(store.AUTOSAVE, False)
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    editor.text_edited(ids[CACHE], "Cache, edited")
    qtbot.waitUntil(lambda: app.repo.load_draft(ids["note"]) is not None, timeout=WAIT_MS)

    # A crash: the window is never closed, and a new one starts on the same library.
    again = _window(qtbot, tmp_path, app.repo)
    again.prefs.set(store.AUTOSAVE, False)
    again.window.open_notebook(app.repo.list_notebooks()[0].id, ids["note"])
    assert again.reader.is_editing()
    assert again.reader.editor is not None
    assert again.reader.editor.tree[ids[CACHE]].content == "Cache, edited"


def test_with_autosave_off_leaving_without_save_discards(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.AUTOSAVE, False)
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.enter_edit_mode()
    assert reader.editor is not None
    reader.editor.text_edited(ids[CACHE], "Cache, edited")
    reader.leave_edit_mode()
    assert app.repo.load_draft(ids["note"]) is None
    assert not reader.is_editing()
    node = app.repo.get_node(ids[CACHE])
    assert node is not None and node.content == CACHE


def test_with_autosave_on_leaving_keeps_the_draft(app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.enter_edit_mode()
    assert reader.editor is not None
    reader.editor.text_edited(ids[CACHE], "Cache, edited")
    reader.leave_edit_mode()
    assert app.repo.load_draft(ids["note"]) is not None


def test_confirm_before_deleting_blocks(qtbot: QtBot, app: App) -> None:
    ids = _open_lecture(app)
    reader = app.reader
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    _click(_row(app, ids[CACHE]))
    asked = reader.drop_blocks()
    assert isinstance(asked, ConfirmPopup)
    assert ids[CACHE] in editor.tree  # nothing yet
    _confirm(qtbot, asked)
    assert ids[CACHE] not in editor.tree
    qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)

    app.prefs.set(store.CONFIRM_DELETE, False)
    _click(_row(app, ids[REFERS]))
    assert reader.remove_lines() is True  # at once
    assert ids[REFERS] not in editor.tree


def test_deleting_a_note_or_notebook_always_asks(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.CONFIRM_DELETE, False)
    ids = _open_lecture(app)
    asked = app.reader.delete_note(ids["note"])
    assert isinstance(asked, ConfirmPopup)
    asked.reject()
    qtbot.waitUntil(lambda: not app.window.findChildren(PopupOverlay), timeout=WAIT_MS)
    app.window.show_notebooks()
    notebooks = app.window.notebooks_screen
    assert notebooks is not None
    assert isinstance(notebooks.delete(app.repo.list_notebooks()[0].id), ConfirmPopup)


def _escape_to_no_selection(app: App, ids: dict[str, int]) -> NodeRow:
    assert app.reader.enter_edit_mode()
    row = _row(app, ids[CACHE])
    _click(row)
    editor = app.reader.note_view.editor
    assert editor is not None
    QTest.keyClick(editor, Qt.Key.Key_Escape)  # stop typing
    QTest.keyClick(row, Qt.Key.Key_Escape)  # clear the selection
    assert (row.hasFocus(), row.outline, row.selected) == (True, Outline.FOCUS, False)
    return row


def test_third_escape_keeps_the_ring_when_off(app: App) -> None:
    ids = _open_lecture(app)
    row = _escape_to_no_selection(app, ids)
    QTest.keyClick(row, Qt.Key.Key_Escape)
    assert row.hasFocus() and row.outline is Outline.FOCUS


def test_third_escape_leaves_the_rows_when_on(app: App) -> None:
    app.prefs.set(store.ESCAPE_LEAVES_ROWS, True)
    ids = _open_lecture(app)
    row = _escape_to_no_selection(app, ids)
    QTest.keyClick(row, Qt.Key.Key_Escape)
    view = app.reader.note_view
    assert not row.hasFocus() and view.hasFocus()
    assert all(r.outline is not Outline.FOCUS for r in view.rows())
    QTest.keyClick(view, Qt.Key.Key_Down)  # the arrow keys still work
    assert row.hasFocus() and app.reader.selected_ids() == (ids[CACHE],)


# Shortcuts


def test_every_bound_shortcut_is_in_the_table_and_listed(app: App) -> None:
    """One table binds the keys and fills the Shortcuts category, so they cannot drift."""
    names = {s.name for s in SHORTCUTS}
    assert len(names) == len(SHORTCUTS)
    bound = bound_names(app.window)
    # Save is bound on the reader (and on the review screen, which exists only in a review).
    assert bound == {s.name for s in SHORTCUTS if not s.widget}
    assert set(app.screen.key_caps) == names
    for item in SHORTCUTS:
        assert app.screen.key_caps[item.name].text() == " / ".join(
            tip_text(form) for form in shown_forms(item)
        )


@pytest.mark.parametrize(
    ("keys", "mac", "caps"),
    [
        ("Ctrl+S", False, ["Ctrl", "S"]),
        ("Ctrl+S", True, ["⌘", "S"]),
        ("Ctrl+Shift+[", True, ["⇧", "⌘", "["]),
        ("Shift+Return", False, ["Shift", "Enter"]),
        ("Ctrl+Shift+Up", False, ["Ctrl", "Shift", "↑"]),
    ],
)
def test_key_caps_show_the_platform_keys(keys: str, mac: bool, caps: list[str]) -> None:
    assert key_caps(keys, mac=mac) == caps


def test_tooltips_and_card_use_the_first_form() -> None:
    collapse = next(s for s in SHORTCUTS if s.name == "collapse_all")
    assert shown_forms(collapse) == ["Ctrl+Shift+["]
    assert tip_keys("save", mac=False) == "Ctrl+S" and tip_keys("save", mac=True) == "⌘S"


# Missing files


def test_a_note_whose_pdf_and_pictures_were_deleted_still_opens(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("General Notes")
    ids = _lecture(app.repo, book.id)
    app.repo.update_note(ids["note"], source_pdf=f"notes/{ids['note']}/source.pdf")
    app.window.open_notebook(book.id, ids["note"])  # neither file exists
    reader = app.reader
    assert reader.note_id == ids["note"] and not reader.is_empty()
    pictures = [r for r in reader.note_view.rows() if isinstance(r, ImageRow)]
    assert pictures and not pictures[0].image_found
    assert not pictures[0].grab().isNull()  # draws the placeholder with its caption
    popup = reader.open_page(ids[CACHE])
    assert popup is not None and popup.page_view.message == PDF_MISSING_MESSAGE


# Wallpapers


def _photo(path: Path, size: QSize | None = None, colour: str = "#ff00ff") -> Path:
    image = QImage(size or QSize(400, 200), QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    image.save(str(path))
    return path


def test_a_wallpaper_shows_only_in_its_place_and_survives_a_restart(
    qtbot: QtBot, tmp_path: Path
) -> None:
    app = _window(qtbot, tmp_path)
    original = _photo(tmp_path / "beach.png")
    picture = WallpaperGallery(tmp_path).add(original)
    app.prefs.set_wallpaper_file(Place.HOME, picture.file_name, (0.5, 0.5))
    home, space = (app.window.wallpaper_layer(p) for p in Place)
    assert home is not None and space is not None
    assert home.showing and not space.showing
    notebooks = app.window.notebooks_screen
    assert notebooks is not None and notebooks.property("wallpaper") is True
    assert app.reader.property("wallpaper") is False
    app.prefs.sync()

    app.window.close()

    original.unlink()
    again = _window(qtbot, tmp_path, app.repo)  # a restart on the same data folder
    again.window.apply_app_settings()
    home, space = (again.window.wallpaper_layer(p) for p in Place)
    assert home is not None and home.showing and home.art is not None
    assert space is not None and not space.showing


def test_gallery_scales_down_and_keeps_one_copy(tmp_path: Path) -> None:
    gallery = WallpaperGallery(tmp_path)
    big = _photo(tmp_path / "big.png", QSize(5000, 1000))
    first = gallery.add(big)
    again = gallery.add(big)
    assert first.file_name == again.file_name and len(gallery.photos()) == 1
    stored = QImage(str(gallery.path(first.file_name)))
    assert max(stored.width(), stored.height()) == 3840
    assert not (tmp_path / "covers").exists()  # kept apart from the cover gallery


def test_videos_get_their_own_message(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + bytes(32))
    with pytest.raises(Exception, match="Videos can't be used as a wallpaper"):
        WallpaperGallery(tmp_path).add(video)


def test_opacity_and_dim_change_at_once_and_each_place_keeps_its_own(app: App) -> None:
    picture = WallpaperGallery(app.folder).add(_photo(app.folder / "p.png"))
    for place in Place:
        app.prefs.set_wallpaper_file(place, picture.file_name, (0.5, 0.5))
    app.prefs.set(store.WALLPAPER[Place.HOME].opacity, 30)
    app.prefs.set(store.WALLPAPER[Place.NOTEBOOK].dim, 70)
    home, space = (app.window.wallpaper_layer(p) for p in Place)
    assert home is not None and space is not None
    assert (home.wallpaper.opacity, home.wallpaper.dim) == (30, 20)
    assert (space.wallpaper.opacity, space.wallpaper.dim) == (60, 70)
    app.window._on_rail("settings")
    assert app.screen.sliders[(Place.HOME, "opacity")].value() == 30
    app.screen.sliders[(Place.NOTEBOOK, "opacity")].setValue(45)  # live from the slider
    assert space.wallpaper.opacity == 45
    preview = app.screen.previews[Place.NOTEBOOK]
    assert preview.wallpaper.opacity == 45 and preview.art is not None


def _painted(wallpaper: store.Wallpaper, tokens: ThemeTokens, path: Path) -> QColor:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter

    from notes_helper.ui.animation import CoverArt

    image = QImage(40, 40, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    paint_wallpaper(painter, QRectF(0, 0, 40, 40), CoverArt(path, False), wallpaper, tokens)
    painter.end()
    return image.pixelColor(20, 20)


def test_opacity_fades_into_the_theme_and_dim_darkens(tmp_path: Path) -> None:
    white = _photo(tmp_path / "white.png", QSize(40, 40), "#ffffff")
    gone = _painted(store.Wallpaper("w", opacity=0, dim=20), DARK, white)
    assert gone.name() == DARK.window_bg  # at 0% the picture is gone
    full = _painted(store.Wallpaper("w", opacity=100, dim=0), LIGHT, white)
    assert full.name() == "#ffffff"
    dimmed = _painted(store.Wallpaper("w", opacity=100, dim=50), LIGHT, white)
    assert dimmed.lightness() < 140  # darker in Light too


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
@pytest.mark.parametrize("picture", ["#ffffff", "#000000", "#ff00ff"])
def test_text_stays_readable_over_any_wallpaper(tokens: ThemeTokens, picture: str) -> None:
    """The worst case: 100% Opacity, 0% Dim, and a picture as bright or dark as it gets.
    Text sits on a surface that lets only ``GLASS_ALPHA`` of the picture through."""
    for surface in (tokens.surface, tokens.surface_sunken):
        top, under = QColor(surface), QColor(picture)
        mixed = QColor.fromRgbF(
            top.redF() * GLASS_ALPHA + under.redF() * (1 - GLASS_ALPHA),
            top.greenF() * GLASS_ALPHA + under.greenF() * (1 - GLASS_ALPHA),
            top.blueF() * GLASS_ALPHA + under.blueF() * (1 - GLASS_ALPHA),
        ).name()
        assert _contrast(tokens.text, mixed) >= 7.0
        assert _contrast(tokens.text_muted, mixed) >= 4.5
    glass = build_qss(tokens, glass=True)
    assert "QWidget {\n    background-color: transparent;" in glass
    assert "QFrame#screenHeader" in glass


def test_animated_wallpaper_plays_and_pauses_when_minimised(qtbot: QtBot, app: App) -> None:
    gif = app.folder / "loop.gif"
    gif.write_bytes(animated_gif(40, 30, ["#ff0000", "#00ff00"], delay_cs=2))
    picture = WallpaperGallery(app.folder).add(gif)
    assert picture.file_name.endswith(".gif")  # kept as it is
    app.prefs.set_wallpaper_file(Place.HOME, picture.file_name, (0.5, 0.5))
    layer = app.window.wallpaper_layer(Place.HOME)
    assert layer is not None and layer.art is not None
    qtbot.waitUntil(layer.art.is_playing, timeout=WAIT_MS)
    app.window.showMinimized()
    qtbot.waitUntil(lambda: not layer.art.is_playing(), timeout=WAIT_MS)  # type: ignore[union-attr]
    app.window.showNormal()
    qtbot.waitUntil(layer.art.is_playing, timeout=WAIT_MS)


def test_play_animations_off_freezes_on_the_first_frame(qtbot: QtBot, app: App) -> None:
    gif = app.folder / "loop.gif"
    gif.write_bytes(animated_gif(40, 30, ["#ff0000", "#00ff00"], delay_cs=2))
    picture = WallpaperGallery(app.folder).add(gif)
    app.prefs.set_wallpaper_file(Place.HOME, picture.file_name, (0.5, 0.5))
    layer = app.window.wallpaper_layer(Place.HOME)
    assert layer is not None and layer.art is not None and layer.art.movie is not None
    qtbot.waitUntil(layer.art.is_playing, timeout=WAIT_MS)
    app.prefs.set(store.ANIMATIONS, False)  # no restart
    assert not animations_enabled() and not layer.art.is_playing()
    assert layer.art.movie.currentFrameNumber() == 0
    app.prefs.set(store.ANIMATIONS, True)
    qtbot.waitUntil(layer.art.is_playing, timeout=WAIT_MS)


@pytest.mark.parametrize("area", [QSizeF(1600, 500), QSizeF(500, 900)], ids=["wide", "narrow"])
def test_the_focus_point_stays_in_view_as_the_window_changes(area: QSizeF) -> None:
    picture = QSizeF(3000, 2000)
    focus = (0.85, 0.2)  # a face near the top right
    shown = fill_source(picture, area, focus)
    point = (focus[0] * picture.width(), focus[1] * picture.height())
    assert shown.left() <= point[0] <= shown.right()
    assert shown.top() <= point[1] <= shown.bottom()


def test_choose_popup_previews_in_the_window_shape(qtbot: QtBot, app: App) -> None:
    app.window._on_rail("settings")
    popup = app.screen.choose_wallpaper(Place.NOTEBOOK)
    assert popup is not None
    size = popup.position_view.size()
    window = app.window.size()
    assert abs(size.width() / size.height() - window.width() / window.height()) < 0.05
    assert window_shape(QSize()) == QSize(300, 188)
    picture = WallpaperGallery(app.folder).add(_photo(app.folder / "p.png"))
    popup.reload()
    popup.pick(picture.file_name)
    popup.position_view.set_focus_point((0.2, 0.5))
    popup.accept()
    wallpaper = app.prefs.wallpaper(Place.NOTEBOOK)
    assert wallpaper.file == picture.file_name and wallpaper.focus[0] < 0.5
    assert app.prefs.wallpaper(Place.HOME).file is None


# Import settings


def test_import_screen_follows_the_default_notebook(app: App) -> None:
    book = app.repo.create_notebook("Physics")
    screen = app.window.import_screen
    assert screen is not None
    app.window.show_import()
    assert screen.notebook_combo.currentIndex() == -1  # ask each time
    assert not screen.import_button.isEnabled()
    app.window.show_notebooks()
    app.prefs.set(store.DEFAULT_NOTEBOOK, book.id)
    app.window.show_import()
    assert screen.notebook_combo.currentData() == book.id


# Export folder


def _export_combo(app: App) -> QComboBox:
    app.window._on_rail("settings")
    app.screen.show_category("storage")
    combo = app.screen.controls[store.EXPORT_FOLDER.key]
    assert isinstance(combo, QComboBox)
    return combo


def _pick(combo: QComboBox, mode: ExportFolder) -> None:
    index = combo.findData(mode)
    combo.setCurrentIndex(index)
    combo.activated.emit(index)  # what Qt does when the user picks it


def test_export_folder_row_shows_the_path_or_none_chosen(app: App, tmp_path: Path) -> None:
    _export_combo(app)
    row = app.screen.export_folder_row
    assert row.title == "Folder"
    assert row.description_label.text() == NO_FOLDER_TEXT
    assert not row.isEnabled()  # only used with "Always this folder"
    app.prefs.set(store.EXPORT_FIXED_FOLDER, str(tmp_path))
    app.prefs.set(store.EXPORT_FOLDER, ExportFolder.FIXED)
    assert row.description_label.text() == str(tmp_path) and row.isEnabled()
    assert not app.screen.export_folder_missing


def test_always_this_folder_asks_for_a_folder_when_none_is_set(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    combo = _export_combo(app)
    asked: list[str] = []
    answer = ""

    def ask(start: str) -> str:
        asked.append(start)
        return answer

    monkeypatch.setattr(app.screen, "_ask_folder", ask)

    _pick(combo, ExportFolder.FIXED)  # cancelled
    assert len(asked) == 1
    assert app.prefs.get(store.EXPORT_FOLDER) is ExportFolder.LAST
    assert combo.currentData() == ExportFolder.LAST  # not stuck on an unset choice

    answer = str(tmp_path)
    _pick(combo, ExportFolder.FIXED)
    assert app.prefs.get(store.EXPORT_FOLDER) is ExportFolder.FIXED
    assert app.prefs.get(store.EXPORT_FIXED_FOLDER) == str(tmp_path)
    assert app.screen.export_folder_row.description_label.text() == str(tmp_path)

    _pick(combo, ExportFolder.LAST)
    _pick(combo, ExportFolder.FIXED)  # a folder is set: no need to ask again
    assert len(asked) == 2 and app.prefs.get(store.EXPORT_FOLDER) is ExportFolder.FIXED


def test_a_missing_export_folder_shows_a_warning(app: App, tmp_path: Path) -> None:
    gone = tmp_path / "exports"
    gone.mkdir()
    app.prefs.set(store.EXPORT_FIXED_FOLDER, str(gone))
    app.prefs.set(store.EXPORT_FOLDER, ExportFolder.FIXED)
    _export_combo(app)
    assert not app.screen.export_folder_missing
    gone.rmdir()
    app.window.show_notebooks()
    app.window._on_rail("settings")  # checked again each time Settings opens
    label = app.screen.export_folder_row.description_label
    assert app.screen.export_folder_missing
    assert label.text() == f"{gone}\n{FOLDER_MISSING_TEXT}"
    assert app.prefs.export_folder(tmp_path) == tmp_path  # and exports use the last folder
    app.prefs.set(store.EXPORT_FOLDER, ExportFolder.LAST)
    assert not app.screen.export_folder_missing  # not in use: no warning


# Two-choice segments, percent fields, sliders


def test_a_two_choice_segment_flips_on_any_click(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("reader")
    width = app.screen.controls[store.READER_WIDTH.key]
    assert isinstance(width, SegmentedControl)
    assert app.prefs.get(store.READER_WIDTH) is store.ReaderWidth.WIDE
    QTest.mouseClick(width.button("wide"), Qt.MouseButton.LeftButton)  # the chosen half
    assert app.prefs.get(store.READER_WIDTH) is store.ReaderWidth.NARROW
    assert width.value == "narrow"
    QTest.mouseClick(width.button("wide"), Qt.MouseButton.LeftButton)  # the other half
    assert app.prefs.get(store.READER_WIDTH) is store.ReaderWidth.WIDE
    row = next(r for r in app.screen.rows("reader") if r.control is width)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))  # icon side
    assert app.prefs.get(store.READER_WIDTH) is store.ReaderWidth.NARROW

    tags = app.screen.controls[store.PAGE_TAGS.key]
    assert isinstance(tags, SegmentedControl)
    QTest.mouseClick(tags.button("hover"), Qt.MouseButton.LeftButton)  # three choices: stays
    assert app.prefs.get(store.PAGE_TAGS) is store.PageTags.HOVER


def test_opacity_and_dimness_have_a_field_for_the_number(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("wallpaper")
    titles = [r.title for r in app.screen.rows("wallpaper")]
    assert "Dimness" in titles and "Dim" not in titles
    opacity = app.screen.percent_fields[(Place.HOME, "opacity")]
    opacity.field.setFocus()
    opacity.field.selectAll()
    QTest.keyClicks(opacity.field, "35")
    QTest.keyClick(opacity.field, Qt.Key.Key_Return)
    assert app.prefs.wallpaper(Place.HOME).opacity == 35
    assert opacity.slider.value() == 35
    opacity.slider.setValue(50)
    assert opacity.field.value() == 50 and app.prefs.wallpaper(Place.HOME).opacity == 50
    dimness = app.screen.percent_fields[(Place.HOME, "dim")]
    assert dimness.field.maximum() == store.MAX_DIM and dimness.field.suffix() == "%"


def test_sliders_sit_on_the_row_without_a_box(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("wallpaper")
    slider = app.screen.sliders[(Place.HOME, "opacity")]
    image = app.window.grab().toImage()
    ratio = image.devicePixelRatio()
    corner = slider.mapTo(app.window, QPoint(1, 1))
    row = next(r for r in app.screen.rows("wallpaper") if r.title == "Opacity")
    beside = row.mapTo(app.window, QPoint(6, row.height() // 2))

    def colour(point: QPoint) -> str:
        return image.pixelColor(round(point.x() * ratio), round(point.y() * ratio)).name()

    assert colour(corner) == colour(beside)


# Recorded shortcuts


def _press(widget: QWidget, key: Qt.Key, mods: Qt.KeyboardModifier) -> None:
    QTest.keyClick(widget, key, mods)


CTRL_ALT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier


def test_recording_new_keys_rebinds_the_shortcut_everywhere(app: App) -> None:
    _open_lecture(app)
    reader = app.reader
    app.window._on_rail("settings")
    app.screen.show_category("shortcuts")
    recorder = app.screen.record_shortcut("collapse_all")
    assert recorder.recording and not recorder.caps.isVisibleTo(recorder)
    _press(recorder, Qt.Key.Key_K, CTRL_ALT)

    assert not recorder.recording
    assert app.prefs.custom_shortcuts() == {"collapse_all": "Ctrl+Alt+K"}
    assert recorder.caps.caps == [key_caps("Ctrl+Alt+K")]
    assert recorder.reset_button.isVisibleTo(recorder)
    bound = reader.findChild(QShortcut, "shortcut_collapse_all")
    assert isinstance(bound, QShortcut)
    assert bound.keys() == [QKeySequence("Ctrl+Alt+K")]  # the old keys no longer fold
    assert shortcuts.tip_text("Ctrl+Alt+K") in reader.collapse_all_button.toolTip()


def test_a_recorded_save_is_what_typing_in_a_row_listens_for() -> None:
    plain = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    new = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_S, CTRL_ALT)
    assert shortcuts.matches("save", plain) and not shortcuts.matches("save", new)
    shortcuts.set_custom({"save": "Ctrl+Alt+S"})
    assert shortcuts.matches("save", new) and not shortcuts.matches("save", plain)
    redo = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Z,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    assert shortcuts.matches("redo", redo)  # the others keep their own keys


@pytest.mark.parametrize(
    ("keys", "problem"),
    [
        ("K", "Add Ctrl or Alt"),
        ("Shift+K", "Add Ctrl or Alt"),
        ("Return", "Add Ctrl or Alt"),
        ("Ctrl+C", "kept for Copy"),
        ("Ctrl+A", "kept for Select all"),
        ("Ctrl+S", "already used by “Save changes”"),
        ("Ctrl+Shift+]", "already used by “Expand all”"),
        ("Ctrl+Y", "already used by “Redo”"),  # a standard key of another action
    ],
)
def test_keys_that_cannot_be_recorded(keys: str, problem: str) -> None:
    found = shortcuts.check_keys("collapse_all", keys)
    assert found is not None and problem in found


@pytest.mark.parametrize("keys", ["F5", "Ctrl+Alt+K", "Alt+Shift+P", "Ctrl+Shift+["])
def test_keys_that_can_be_recorded(keys: str) -> None:
    assert shortcuts.check_keys("collapse_all", keys) is None


def test_a_clash_is_named_and_recording_goes_on_until_escape(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("shortcuts")
    recorder = app.screen.record_shortcut("expand_all")
    row = next(r for r in app.screen.rows("shortcuts") if r.control is recorder)
    _press(recorder, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert recorder.recording and app.prefs.custom_shortcuts() == {}
    assert "Save changes" in row.description_label.text()
    assert row.description_label.property("warning") is True
    QTest.keyClick(recorder, Qt.Key.Key_Escape)
    assert not recorder.recording
    assert row.description_label.text() == shortcuts.shortcut("expand_all").description
    assert row.description_label.property("warning") is False


def test_recording_holds_back_the_apps_own_shortcuts(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("shortcuts")
    recorder = app.screen.record_shortcut("save")
    override = QKeyEvent(
        QEvent.Type.ShortcutOverride, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier
    )
    QApplication.sendEvent(recorder, override)
    assert override.isAccepted()  # Ctrl+N goes to the recorder, not New notebook
    recorder.stop()
    later = QKeyEvent(
        QEvent.Type.ShortcutOverride, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier
    )
    later.ignore()
    QApplication.sendEvent(recorder, later)
    assert not later.isAccepted()


def test_starting_one_recording_stops_another(app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("shortcuts")
    first = app.screen.record_shortcut("undo")
    second = app.screen.record_shortcut("redo")
    assert second.recording and not first.recording


def test_own_keys_reset_and_reset_to_defaults(qtbot: QtBot, app: App) -> None:
    app.window._on_rail("settings")
    app.screen.show_category("shortcuts")
    recorder = app.screen.record_shortcut("undo")
    _press(recorder, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # its own keys
    assert app.prefs.custom_shortcuts() == {}  # nothing to remember
    assert not recorder.reset_button.isVisibleTo(recorder)

    app.prefs.set_custom_shortcut("undo", "Ctrl+Alt+U")
    assert recorder.reset_button.isVisibleTo(recorder)
    recorder.reset_button.click()
    assert app.prefs.custom_shortcuts() == {}
    assert recorder.caps.caps == [key_caps("Ctrl+Z")]

    app.prefs.set_custom_shortcut("undo", "Ctrl+Alt+U")
    app.prefs.set_custom_shortcut("move_under", "F6")
    popup = app.screen.ask_reset()
    _confirm(qtbot, popup)
    assert app.prefs.custom_shortcuts() == {} and not shortcuts.is_custom("move_under")


def test_fixed_keys_cannot_be_recorded(app: App) -> None:
    fixed = {s.name for s in SHORTCUTS if s.widget}
    assert fixed and fixed.isdisjoint(app.screen.recorders)
    assert set(app.screen.recorders) == {s.name for s in SHORTCUTS} - fixed
    for name in fixed:
        assert app.screen.key_caps[name].toolTip() == FIXED_KEYS_TIP
    shortcuts.set_custom({"toggle_row": "Ctrl+Alt+T"})
    assert not shortcuts.is_custom("toggle_row")


def test_recorded_keys_survive_a_restart(qtbot: QtBot, tmp_path: Path) -> None:
    app = _window(qtbot, tmp_path)
    app.prefs.set_custom_shortcut("new_notebook", "Ctrl+Alt+N")
    app.prefs.sync()
    app.window.close()
    shortcuts.set_custom({})
    again = _window(qtbot, tmp_path, app.repo)
    again.window.apply_app_settings()
    bound = again.window.findChild(QShortcut, "shortcut_new_notebook")
    assert isinstance(bound, QShortcut) and bound.keys() == [QKeySequence("Ctrl+Alt+N")]
    assert again.screen.key_caps["new_notebook"].caps == [key_caps("Ctrl+Alt+N")]
