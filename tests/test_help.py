"""Help and first run (task 5.3): empty states, tooltips, the Getting started notebook,
the Help menu, the shortcuts overlay, the editing guide and one-time tips.

Checks, as in the task's "Done when": an empty notebook offers a PDF drop zone (which
imports at once) and New note; a fresh install opens on the Notebooks screen with the
Getting started notebook and the intro; every icon-only button has a tooltip, with its keys
where it has some; the editing guide opens from its button and F1 in edit mode, and typing
goes on while it is open; the guide and the overlay show the keys of the shortcut table;
Help > Getting started makes the guide again once deleted; each tip shows once, and Show
tips again brings them back.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import lecture_pdf
from notes_helper.app import apply_theme
from notes_helper.core.guide import (
    EDITING_TITLE,
    GUIDE_NOTEBOOK_NAME,
    guide_notes,
    guide_shortcuts,
)
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.db.files import delete_notebook, note_dir
from notes_helper.ui import shortcuts
from notes_helper.ui.help.editing_guide import EditingGuidePanel
from notes_helper.ui.help.guide_notebook import (
    editing_note_id,
    guide_id,
    keys_text,
    mouse_text,
    reset_guide,
)
from notes_helper.ui.help.practice_banner import MESSAGE
from notes_helper.ui.help.shortcuts_popup import ShortcutsPopup, intro_text
from notes_helper.ui.help.tips import (
    ALL_TIPS_ON_TEXT,
    EDIT_TIP,
    REVIEW_TIP,
    TIPS,
    Tip,
    TipBanner,
    offer_tip,
    tips_again_text,
)
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay, popup_open
from notes_helper.ui.reader.drop_zone import PdfDropZone
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import KeyCaps
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.shortcuts import SHORTCUTS, shown_forms, tip_keys
from notes_helper.ui.side_rail import NOTEBOOKS
from notes_helper.ui.theme import DARK

WAIT_MS = 10_000


@dataclass
class App:
    repo: Repository
    folder: Path
    prefs: AppSettings
    window: MainWindow

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    @property
    def notebooks(self) -> NotebooksScreen:
        screen = self.window.notebooks_screen
        assert screen is not None
        return screen

    @property
    def import_screen(self) -> ImportScreen:
        screen = self.window.import_screen
        assert screen is not None
        return screen


@pytest.fixture(autouse=True)
def _theme_and_keys(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    shortcuts.set_custom({})  # keys recorded in a test are not left for the next
    qapp.setStyleSheet("")


def _window(qtbot: QtBot, folder: Path, *, start: bool = False) -> App:
    """The app's window, as ``app.run`` builds it; ``start`` also makes the guide, as
    every start of the app does."""
    db_path = folder / "library.db"
    repo = Repository(connect(db_path))
    prefs = AppSettings()
    if start:
        reset_guide(repo, prefs, folder)
    window = MainWindow(
        ImportScreen(repo, db_path, folder, prefs=prefs),
        notebooks_screen=NotebooksScreen(repo, folder),
        prefs=prefs,
    )
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    return App(repo, folder, prefs, window)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _wait_closed(qtbot: QtBot, app: App) -> None:
    qtbot.waitUntil(lambda: not app.window.findChildren(PopupOverlay), timeout=WAIT_MS)


def _open_guide(app: App) -> int:
    """Help > Getting started; returns the guide's id."""
    app.window.help_menu.getting_started_action.trigger()
    notebook_id = guide_id(app.repo, app.prefs)
    assert notebook_id is not None and app.reader.notebook_id == notebook_id
    return notebook_id


def _open_guide_in_edit_mode(app: App) -> int:
    """Open the Getting started notebook on its editing chapter, in edit mode."""
    app.window.open_guide_chapter()
    notebook_id = guide_id(app.repo, app.prefs)
    assert notebook_id is not None
    assert app.reader.note_id == editing_note_id(app.repo, notebook_id)
    assert app.reader.enter_edit_mode()
    return notebook_id


def _all_text(repo: Repository, notebook_id: int) -> str:
    texts = []
    for note in repo.list_notes(notebook_id):
        texts.append(note.title)
        stack = list(repo.load_tree(note.id))
        while stack:
            item = stack.pop()
            texts.append(item.node.content)
            stack.extend(item.children)
    return "\n".join(texts)


def _first_text_node(reader: ReaderScreen) -> int:
    editor = reader.editor
    assert editor is not None
    return next(n.id for n in editor.tree.walk() if n.content)


# The Getting started sandbox


def test_every_start_makes_the_guide_again_clean(tmp_path: Path) -> None:
    repo = Repository(connect())
    prefs = AppSettings()
    first = reset_guide(repo, prefs, tmp_path)  # a fresh install
    assert first.name == GUIDE_NOTEBOOK_NAME and prefs.get(store.GUIDE_NOTEBOOK) == first.id
    notes = repo.list_notes(first.id)
    assert len(notes) == len(guide_notes(str, str))  # every note of the guide
    clean = _all_text(repo, first.id)
    # The student plays: renames a note, adds one, leaves a draft and a picture folder.
    repo.update_note(notes[0].id, title="Mine now")
    repo.create_note(first.id, "Scratch")
    picture_dir = note_dir(tmp_path, notes[1].id)
    picture_dir.mkdir(parents=True)
    (picture_dir / "image.png").write_bytes(b"png")

    again = reset_guide(repo, prefs, tmp_path)  # the next start
    assert prefs.get(store.GUIDE_NOTEBOOK) == again.id
    assert [n.name for n in repo.list_notebooks()] == [GUIDE_NOTEBOOK_NAME]  # one, not two
    assert _all_text(repo, again.id) == clean
    assert not picture_dir.exists()

    repo.delete_notebook(again.id)  # gone somehow: made again all the same
    assert reset_guide(repo, prefs, tmp_path).name == GUIDE_NOTEBOOK_NAME


def test_a_fresh_install_opens_on_the_intro(qtbot: QtBot, tmp_path: Path) -> None:
    app = _window(qtbot, tmp_path, start=True)
    screen = app.notebooks
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None  # there, but hidden
    assert app.window.current_page() is screen
    assert screen.cards() == [] and screen.count_pill.text() == "0 notebooks"
    assert screen.intro_box.isVisible() and screen.intro_new_button.isVisible()
    assert tip_keys("help") in screen.intro_help.text() and "?" in screen.intro_help.text()
    assert not screen.no_match_row.isVisible()
    screen.search.setText("getting")
    assert screen.cards() == []  # not found by search either
    screen.search.clear()

    screen.intro_new_button.click()  # New Notebook, from the intro
    popups = [p for p in app.window.findChildren(PopupOverlay) if not p._closing]
    assert len(popups) == 1
    popups[0].popup.accept()
    _wait_closed(qtbot, app)
    app.window.show_notebooks()
    assert len(screen.cards()) == 1 and screen.intro_box.isHidden()


def test_the_guide_is_hidden_from_notebook_lists(qtbot: QtBot, tmp_path: Path) -> None:
    app = _window(qtbot, tmp_path, start=True)
    book = app.repo.create_notebook("Physics")
    guide = guide_id(app.repo, app.prefs)
    app.import_screen.refresh_notebooks()
    combo = app.import_screen.notebook_combo
    assert combo.findData(book.id) >= 0 and combo.findData(guide) < 0
    settings = app.window.settings_screen
    assert settings is not None
    settings.refresh()
    assert settings.notebook_combo.findData(book.id) >= 0
    assert settings.notebook_combo.findData(guide) < 0


def test_the_guide_is_a_sandbox_that_opens_clean(qtbot: QtBot, app: App) -> None:
    first = _open_guide(app)
    clean = _all_text(app.repo, first)
    reader = app.reader
    assert reader.note is not None and reader.note.title == "Welcome"
    assert not reader.is_new_note() and not reader.is_editing()  # opens to read, as saved
    assert reader.enter_edit_mode()  # free to edit
    node = _first_text_node(reader)
    reader.note_view.edit(node)
    box = reader.note_view.editor
    assert box is not None
    QTest.keyClicks(box, " PLAYED")
    reader.save_edits()
    assert "PLAYED" in _all_text(app.repo, first)

    _open_guide(app)  # from inside: left as it is
    assert guide_id(app.repo, app.prefs) == first and "PLAYED" in _all_text(app.repo, first)

    app.window.show_notebooks()
    again = _open_guide(app)  # opened again from outside: clean
    assert _all_text(app.repo, again) == clean
    assert app.repo.get_notebook(first) is None or again == first


def test_leaving_the_guide_mid_edit_leaves_nothing(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    reader.note_view.edit(_first_text_node(reader))
    box = reader.note_view.editor
    assert box is not None
    QTest.keyClicks(box, " DRAFT")  # autosaved as a draft
    rail = app.window.side_rail
    assert rail is not None
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)
    app.window.open_guide_chapter()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None and reader.notebook_id == guide
    assert not reader.is_editing()  # no draft to recover
    assert "DRAFT" not in _all_text(app.repo, guide)
    assert all(app.repo.load_draft(n.id) is None for n in app.repo.list_notes(guide))


def test_nothing_is_imported_into_the_guide(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    app.prefs.set(store.DEFAULT_NOTEBOOK, book.id)
    guide = _open_guide(app)
    app.reader.import_action.trigger()  # + > Import PDF... in the guide
    screen = app.import_screen
    assert app.window.current_page() is screen
    assert screen.notebook_combo.currentData() == book.id  # the default, not the guide

    pdf = lecture_pdf(app.folder / "in")
    app.window.import_pdf(guide, pdf)  # a PDF dropped while in the guide
    assert app.window.current_page() is screen and not screen.is_importing()
    assert screen.file_label.text() == pdf.name  # waiting for the student to start it


def test_the_guide_shows_the_keys_in_use(app: App) -> None:
    app.window.open_guide_chapter()
    reader = app.reader
    text = " ".join(row.text for row in reader.note_view.rows())
    assert keys_text("edit") in text and keys_text("save") in text
    assert mouse_text("Shift+Click") in text


def test_keys_follow_the_platform() -> None:
    assert keys_text("save", mac=False) == "Ctrl+S"
    assert keys_text("save", mac=True) == "⌘S"
    assert keys_text("row_moves", mac=False) == "↑ / ↓"
    assert mouse_text("Ctrl+Click", mac=True) == "⌘Click"
    assert mouse_text("Shift+Click", mac=False) == "Shift+Click"


def test_recorded_keys_are_written_into_a_new_guide(tmp_path: Path) -> None:
    shortcuts.set_custom({"edit": "Ctrl+Alt+E"})
    repo = Repository(connect())
    notebook = reset_guide(repo, AppSettings(), tmp_path)
    note = next(n for n in repo.list_notes(notebook.id) if n.title == EDITING_TITLE)
    first = repo.load_tree(note.id)[0].node.content
    assert shortcuts.tip_text("Ctrl+Alt+E") in first


# Empty states


def _mime(path: Path) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    return mime


def _drop(zone: PdfDropZone, path: Path) -> bool:
    """Drag ``path`` onto the drop zone and drop it; True if the zone took it. (Sent to
    the zone itself: what it refuses goes on to the window, which takes any one file.)"""
    mime = _mime(path)
    point = QPointF(zone.width() / 2, zone.height() / 2)
    actions = Qt.DropAction.CopyAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(point, actions, mime, buttons, mods)
    enter.ignore()
    zone.dragEnterEvent(enter)
    if not enter.isAccepted():
        return False
    assert zone.is_dragging()  # it lights up
    drop = QDropEvent(point, actions, mime, buttons, mods)
    drop.ignore()
    zone.dropEvent(drop)
    return drop.isAccepted()


def test_an_empty_notebook_offers_a_drop_zone_and_new_note(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    app.window.open_notebook(book.id)
    reader = app.reader
    assert reader.is_empty()
    assert reader.drop_zone.isVisible() and reader.empty_new_button.isVisible()
    assert "Drop a lecture PDF here or" in reader.drop_zone.label.text()
    assert reader.empty_import_button.text() == "choose a file"

    assert not _drop(reader.drop_zone, app.folder / "notes.txt")  # only a PDF
    assert not reader.drop_zone.is_dragging()

    app.prefs.set(store.REVIEW_IMPORTS, True)
    pdf = lecture_pdf(app.folder / "in")
    assert _drop(reader.drop_zone, pdf)
    screen = app.import_screen
    assert app.window.current_page() is screen
    assert screen.notebook_combo.currentData() == book.id
    qtbot.waitUntil(lambda: app.window.review_screen is not None, timeout=WAIT_MS)
    review = app.window.review_screen
    assert review is not None and review.pending.notebook == book.id

    review.back_button.click()  # nothing saved; New note works too
    app.window.open_notebook(book.id)
    reader.empty_new_button.click()
    assert not reader.is_empty() and reader.is_editing() and reader.is_new_note()


def test_a_search_with_no_results_says_so(qtbot: QtBot, app: App) -> None:
    """The bar's own ✕ and Escape clear it: no Clear search button, in a note or on Home."""
    _open_guide(app)
    reader = app.reader
    reader.search.setText("zzzz not in the guide")
    assert reader.match_count.text() == "No matches"
    assert not [b for b in reader.findChildren(QAbstractButton) if b.text() == "Clear search"]
    QTest.keyClick(reader.search, Qt.Key.Key_Escape)
    assert reader.search.text() == "" and not reader.match_count.isVisible()

    app.repo.create_notebook("Physics")
    app.window.show_notebooks()
    screen = app.notebooks
    screen.search.setText("chemistry")
    qtbot.waitUntil(screen.no_match_row.isVisible, timeout=3_000)  # after a pause (8.23)
    assert not [b for b in screen.findChildren(QAbstractButton) if b.text() == "Clear search"]
    QTest.keyClick(screen.search, Qt.Key.Key_Escape)
    assert screen.search.text() == "" and screen.no_match_row.isHidden()


# Tooltips


def _icon_only_buttons(root: QWidget) -> list[QAbstractButton]:
    return [
        b
        for b in root.findChildren(QAbstractButton)
        if not b.text() and not b.icon().isNull() and b.isVisibleTo(root.window())
    ]


def test_every_icon_only_button_has_a_tooltip(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    app.reader.set_editing_guide_open(True)
    reader = app.reader
    reader.note_view.edit(_first_text_node(reader))
    reader.search.setText("PDF")  # the search's clear button shows now
    clear = [b for b in _icon_only_buttons(reader) if b.parentWidget() is reader.search]
    assert len(clear) == 2 and all(b.toolTip() for b in clear)
    seen = set()
    for page in (app.reader, app.notebooks, app.window.side_rail):
        assert page is not None
        if page is app.notebooks:
            app.window.show_notebooks()
        for button in _icon_only_buttons(page):
            assert button.toolTip(), f"{button.objectName()} {button.accessibleName()}"
            seen.add(button)
    assert len(seen) > 20


def test_tooltips_name_the_keys_of_the_table(app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader, rail = app.reader, app.window.side_rail
    assert rail is not None
    expected = {
        rail.help_button: f"Help ({tip_keys('help')})",
        reader.toolbar.help_button: f"Editing guide ({tip_keys('help')})",
        reader.edit_button: f"Save and stop editing ({tip_keys('edit')})",
        reader.undo_button: f"Undo ({tip_keys('undo')})",
        reader.previous_button: f"Previous match ({tip_keys('previous_match')})",
        reader.next_button: f"Next match ({tip_keys('next_match')})",
        reader.collapse_all_button: f"Collapse all ({tip_keys('collapse_all')})",
    }
    for button, tip in expected.items():
        assert button.toolTip() == tip
    reader.save_edits()
    assert reader.edit_button.toolTip() == f"Edit this note ({tip_keys('edit')})"
    assert tip_keys("edit") == shortcuts.tip_text("Ctrl+E")

    app.prefs.set_custom_shortcut("edit", "Ctrl+Alt+E")  # recorded keys follow at once
    assert reader.edit_button.toolTip() == f"Edit this note ({shortcuts.tip_text('Ctrl+Alt+E')})"


# Keys


def test_ctrl_e_edits_and_saves(qtbot: QtBot, app: App) -> None:
    _open_guide(app)
    reader = app.reader
    reader.note_view.setFocus()
    QTest.keyClick(reader.note_view, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert reader.is_editing()
    QTest.keyClick(reader.note_view, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert not reader.is_editing()


def test_f1_opens_the_help_menu_outside_edit_mode(qtbot: QtBot, app: App) -> None:
    menu = app.window.help_menu
    QTest.keyClick(app.notebooks.search, Qt.Key.Key_F1)
    qtbot.waitUntil(menu.isVisible, timeout=WAIT_MS)
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == [
        "Getting started",
        "Editing guide",
        "Keyboard shortcuts",
        "Show tips again",
    ]
    menu.close()
    rail = app.window.side_rail
    assert rail is not None
    rail.help_button.click()
    qtbot.waitUntil(menu.isVisible, timeout=WAIT_MS)
    menu.close()


# The editing guide


def test_the_editing_guide_opens_from_the_toolbar_and_f1(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    assert not reader.is_editing_guide_open()
    reader.note_view.edit(_first_text_node(reader))
    box = reader.note_view.editor
    assert box is not None and box.hasFocus()

    QTest.mouseClick(reader.toolbar.help_button, Qt.MouseButton.LeftButton)
    assert reader.is_editing_guide_open() and reader.toolbar.help_button.isChecked()
    assert box.hasFocus()  # the button and the panel never take the focus
    QTest.keyClick(box, Qt.Key.Key_F1)
    assert not reader.is_editing_guide_open() and not app.window.help_menu.isVisible()
    QTest.keyClick(box, Qt.Key.Key_F1)
    assert reader.is_editing_guide_open() and box.hasFocus()


def test_typing_goes_on_with_the_guide_open(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    reader.set_editing_guide_open(True)
    node = _first_text_node(reader)
    reader.note_view.edit(node)
    box = reader.note_view.editor
    assert box is not None
    box.moveCursor(box.textCursor().MoveOperation.End)
    QTest.keyClicks(box, " typed")
    editor = reader.editor
    assert editor is not None and editor.tree[node].content.endswith(" typed")
    QTest.keyClick(box, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)  # undo still works
    assert reader.is_editing_guide_open()
    guide = reader.editing_guide
    assert guide.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert guide.scroll_area.focusPolicy() == Qt.FocusPolicy.NoFocus
    for button in guide.findChildren(QAbstractButton):
        assert button.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_the_guide_stays_as_last_left(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    reader.set_editing_guide_open(True)
    reader.save_edits()
    assert not reader.is_editing_guide_open()  # not editing: hidden (task 5.9)
    assert reader.enter_edit_mode() and reader.is_editing_guide_open()  # left open: back
    reader.editing_guide.close_button.click()
    assert not reader.is_editing_guide_open() and not app.prefs.get(store.EDITING_GUIDE_OPEN)
    reader.set_editing_guide_open(True)
    again = ReaderScreen(app.repo, app.folder, prefs=app.prefs)  # a restart, same settings
    qtbot.addWidget(again)
    assert not again.editing_guide.isVisibleTo(again)  # reading: hidden
    assert app.prefs.get(store.EDITING_GUIDE_OPEN)  # until editing starts


def test_the_guide_links_to_the_editing_chapter(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    note = app.repo.create_note(book.id, "Waves", "notes/1/source.pdf")
    app.window.open_notebook(book.id, note.id)
    app.reader.set_editing_guide_open(True)
    app.reader.editing_guide.chapter_link.click()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None  # made, as there was none
    assert app.reader.notebook_id == guide and app.reader.note is not None
    assert app.reader.note.title == EDITING_TITLE


def test_help_editing_guide_from_the_notebooks_screen(app: App) -> None:
    app.window.help_menu.editing_guide_action.trigger()
    reader = app.reader
    assert app.window.current_page() is reader and reader.is_editing_guide_open()
    assert reader.note is not None and reader.note.title == EDITING_TITLE


# Same keys as the table


def _caps_text(forms: list[str]) -> str:
    return KeyCaps(forms).text()


def test_the_overlay_and_the_guide_list_the_keys_of_the_table(qtbot: QtBot, app: App) -> None:
    popup = app.window.show_shortcuts()
    assert isinstance(popup, ShortcutsPopup) and popup_open(app.window)
    assert set(popup.key_caps) == {s.name for s in SHORTCUTS}
    for item in SHORTCUTS:
        assert popup.key_caps[item.name].text() == _caps_text(shown_forms(item))
    assert app.window.show_shortcuts() is None  # not twice
    QTest.keyClick(popup, Qt.Key.Key_Escape)
    _wait_closed(qtbot, app)

    guide = EditingGuidePanel()
    qtbot.addWidget(guide)
    assert set(guide.key_caps) == guide_shortcuts()
    for name, caps in guide.key_caps.items():
        assert caps.text() == _caps_text(shown_forms(shortcuts.shortcut(name)))
    assert {"Click", "Shift+Click", "Ctrl+Click", "Drag"} <= set(guide.mouse_caps)


def test_recorded_keys_show_in_the_overlay_and_the_guide(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    app.prefs.set_custom_shortcut("move_under", "F6")
    assert reader.editing_guide.key_caps["move_under"].text() == _caps_text(["F6"])
    popup = app.window.show_shortcuts()
    assert popup is not None and popup.key_caps["move_under"].text() == _caps_text(["F6"])
    popup.reject()
    _wait_closed(qtbot, app)


def test_the_overlay_says_where_to_change_keys() -> None:
    assert "Settings > Shortcuts" in intro_text(mac=False)
    assert "⌘" in intro_text(mac=True)


# Getting started


def test_help_getting_started_brings_the_guide_back(qtbot: QtBot, app: App) -> None:
    first = _open_guide(app)
    delete_notebook(app.repo, first, app.folder)  # somehow gone
    app.window.show_notebooks()
    again = _open_guide(app)
    assert app.repo.get_notebook(again) is not None
    assert app.reader.note is not None and app.reader.note.title == "Welcome"


# Tips


def test_offer_tip_shows_each_tip_once() -> None:
    prefs = AppSettings()
    banner = TipBanner()
    assert offer_tip(banner, prefs, REVIEW_TIP)
    assert not banner.isHidden() and banner.label.text() == REVIEW_TIP.text
    banner.dismiss_button.click()
    assert banner.isHidden()
    assert not offer_tip(banner, prefs, REVIEW_TIP) and banner.isHidden()
    assert prefs.seen_tips() == {REVIEW_TIP.name}
    prefs.show_tips_again()
    assert prefs.seen_tips() == frozenset() and offer_tip(banner, prefs, REVIEW_TIP)
    assert not offer_tip(banner, None, EDIT_TIP)  # no settings: no tips
    assert tip_keys("help") in EDIT_TIP.message()
    assert {t.name for t in TIPS} == {REVIEW_TIP.name, EDIT_TIP.name}


def test_the_edit_mode_tip_shows_once(qtbot: QtBot, app: App) -> None:
    _open_guide_in_edit_mode(app)
    reader = app.reader
    banner = reader.toolbar.tip_banner
    assert banner.isVisible() and banner.tip is EDIT_TIP
    reader.save_edits()
    assert banner.isHidden()
    assert reader.enter_edit_mode()
    assert banner.isHidden()  # once only
    reader.save_edits()

    app.window.help_menu.show_tips_action.trigger()  # Help > Show tips again
    assert reader.enter_edit_mode() and banner.isVisible()
    banner.dismiss_button.click()
    assert banner.isHidden() and reader.is_editing()


def test_the_review_tip_shows_once(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.REVIEW_IMPORTS, True)
    pdf = lecture_pdf(app.folder / "in")

    def review_once() -> Tip | None:
        """Import the PDF, look at the review's tip, and leave without saving."""
        screen = app.import_screen
        app.window.show_import()
        screen.set_pdf(pdf)
        screen.notebook_combo.setCurrentIndex(screen.notebook_combo.count() - 1)  # New...
        screen.notebook_name.setText("Computer")
        screen.import_button.click()
        qtbot.waitUntil(lambda: app.window.review_screen is not None, timeout=WAIT_MS)
        review = app.window.review_screen
        assert review is not None
        shown = review.tip_banner.tip if not review.tip_banner.isHidden() else None
        review.back_button.click()
        assert app.window.review_screen is None
        return shown

    assert review_once() is REVIEW_TIP
    assert review_once() is None  # not again

    settings = app.window.settings_screen
    assert settings is not None
    settings.show_tips_button.click()  # Settings > About > Show tips again
    assert review_once() is REVIEW_TIP


def test_show_tips_again_says_where_the_tips_will_show(qtbot: QtBot, app: App) -> None:
    app.window.open_settings()  # as the student does, then About
    settings = app.window.settings_screen
    assert settings is not None
    settings.show_category("about")
    button, label = settings.show_tips_button, settings.tips_row.description_label
    assert not button.isEnabled() and label.text() == ALL_TIPS_ON_TEXT  # nothing seen yet
    app.prefs.set_tip_seen(EDIT_TIP.name)  # a tip shows somewhere: the button wakes up
    assert button.isEnabled()
    assert button.isVisible()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)  # a real click, as in use
    assert label.text() == tips_again_text()
    assert "when you edit a note" in label.text()
    assert "when you review an imported PDF" in label.text()
    assert not button.isEnabled() and app.prefs.seen_tips() == frozenset()


def test_the_help_menu_item_waits_for_a_seen_tip(qtbot: QtBot, app: App) -> None:
    menu = app.window.help_menu
    menu.aboutToShow.emit()
    assert not menu.show_tips_action.isEnabled()
    app.prefs.set_tip_seen(REVIEW_TIP.name)
    menu.aboutToShow.emit()
    assert menu.show_tips_action.isEnabled()
    menu.show_tips_action.trigger()
    assert app.prefs.seen_tips() == frozenset()


def test_show_tips_again_survives_a_restart(tmp_path: Path) -> None:
    path = str(tmp_path / "settings.ini")
    prefs = AppSettings(QSettings(path, QSettings.Format.IniFormat))
    prefs.set_tip_seen(EDIT_TIP.name)
    prefs.sync()
    again = AppSettings(QSettings(path, QSettings.Format.IniFormat))
    assert again.tip_seen(EDIT_TIP.name) and not again.tip_seen(REVIEW_TIP.name)
    again.show_tips_again()
    again.sync()
    assert not AppSettings(QSettings(path, QSettings.Format.IniFormat)).tip_seen(EDIT_TIP.name)
    again.reset()  # Reset to defaults leaves the help state alone
    again.set(store.GUIDE_NOTEBOOK, 7)
    again.reset()
    assert again.get(store.GUIDE_NOTEBOOK) == 7


def test_getting_started_shows_the_practice_banner(app: App) -> None:
    """Task 7.9: a banner says the guide is a practice notebook; other notebooks have
    none, and it cannot be dismissed or focused."""
    from notes_helper.ui.help.practice_banner import MESSAGE, PracticeBanner

    _open_guide(app)
    banner = app.reader.practice_banner
    assert isinstance(banner, PracticeBanner)
    assert banner.isVisible() and banner.message_label.text() == MESSAGE
    assert "cleared when you leave" in MESSAGE
    assert banner.focusPolicy() == Qt.FocusPolicy.NoFocus
    # Nothing to close it: its one button copies the guide (task 7.10).
    assert [b for b in banner.findChildren(QAbstractButton) if b.isVisible()] == [
        banner.copy_button
    ]
    other = app.repo.create_notebook("Physics")
    app.repo.create_note(other.id, "Waves")
    app.window.open_notebook(other.id)
    assert app.reader.notebook_id == other.id
    assert not banner.isVisible()
    _open_guide(app)
    assert banner.isVisible()


# Copy Getting started to my notebooks (task 7.10)


def _click(button: QAbstractButton) -> None:
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def _focus_in_note(reader: ReaderScreen) -> bool:
    focus = QApplication.focusWidget()
    view = reader.note_view
    return focus is not None and (focus is view or view.isAncestorOf(focus))


def _copies(app: App, guide: int) -> list[int]:
    return [b.id for b in app.repo.list_notebooks() if b.id != guide]


def _type_in_guide(app: App, text: str) -> int:
    """Edit mode on the guide's editing chapter, ``text`` typed at the end of its first
    text row. Returns the guide's id."""
    guide = _open_guide_in_edit_mode(app)
    reader = app.reader
    reader.note_view.edit(_first_text_node(reader))
    box = reader.note_view.editor
    assert box is not None
    QTest.keyClick(box, Qt.Key.Key_End)
    QTest.keyClicks(box, text)
    return guide


def test_copy_keeps_the_guide_with_its_edits_and_pictures(qtbot: QtBot, app: App) -> None:
    guide = _type_in_guide(app, " MINE")
    reader = app.reader
    assert reader.save_edits()
    note = app.repo.list_notes(guide)[0]  # a picture the student added, with its file
    picture = f"notes/{note.id}/images/shot.png"
    (app.folder / picture).parent.mkdir(parents=True, exist_ok=True)
    (app.folder / picture).write_bytes(b"png")
    app.repo.add_node(note.id, NodeType.IMAGE, "My screenshot", image_path=picture)
    rows = reader.note_view.visible_rows()
    reader.note_view.focus_row(rows[1])

    _click(reader.practice_banner.copy_button)
    [copy_id] = _copies(app, guide)
    copy = app.repo.get_notebook(copy_id)
    assert copy is not None and copy.name == "Getting started (copy)"
    assert "MINE" in _all_text(app.repo, copy_id) and "My screenshot" in _all_text(
        app.repo, copy_id
    )
    copied_note = app.repo.list_notes(copy_id)[0]
    images = [n for n in app.repo.load_tree(copied_note.id) if n.node.type is NodeType.IMAGE]
    path = images[-1].node.image_path
    assert path == f"notes/{copied_note.id}/images/shot.png"
    assert (app.folder / path).read_bytes() == b"png"
    # The student stays in the guide, the focus on the row they were on.
    assert reader.notebook_id == guide and QApplication.focusWidget() is rows[1]
    banner = reader.practice_banner
    assert "Getting started (copy)" in banner.message_label.text()
    assert banner.open_button.isVisible()

    reader.note_view.focus_row(rows[0])
    _click(banner.copy_button)  # a second copy is numbered
    names = sorted(b.name for b in app.repo.list_notebooks() if b.id != guide)
    assert names == ["Getting started (copy 2)", "Getting started (copy)"]
    assert _focus_in_note(reader)


def test_the_copy_is_ordinary_and_the_guide_still_resets(qtbot: QtBot, app: App) -> None:
    guide = _type_in_guide(app, " MINE")
    reader = app.reader
    assert reader.save_edits()
    _click(reader.practice_banner.copy_button)
    [copy_id] = _copies(app, guide)

    _click(reader.practice_banner.open_button)  # Open copy: the guide is left
    assert reader.notebook_id == copy_id and _focus_in_note(reader)
    assert not reader.practice_banner.isVisible()
    app.window.show_notebooks()
    assert app.notebooks.card(copy_id) is not None  # in the grid
    assert app.notebooks.card(guide) is None

    _open_guide(app)  # opened again: made clean, the copy left as it is
    new_guide = guide_id(app.repo, app.prefs)
    assert new_guide is not None and new_guide != guide
    assert app.repo.get_notebook(guide) is None
    assert "MINE" not in _all_text(app.repo, new_guide)
    assert "MINE" in _all_text(app.repo, copy_id)
    banner = reader.practice_banner
    assert banner.message_label.text() == MESSAGE and not banner.open_button.isVisible()
    rail = app.window.side_rail
    assert rail is not None
    _click(rail.button(NOTEBOOKS))
    app.window.open_notebook(copy_id)  # the copy is never reset when left
    _click(rail.button(NOTEBOOKS))
    assert "MINE" in _all_text(app.repo, copy_id)


def _copy_popup(app: App) -> ConfirmPopup:
    reader = app.reader
    _click(reader.practice_banner.copy_button)
    [overlay] = app.window.findChildren(PopupOverlay)
    popup = overlay.popup
    assert isinstance(popup, ConfirmPopup) and popup.objectName() == "copyGuidePopup"
    assert popup.other_button is not None
    return popup


def test_copy_in_edit_mode_asks_save_or_cancel_first(qtbot: QtBot, app: App) -> None:
    guide = _type_in_guide(app, " SAVED")
    reader = app.reader

    popup = _copy_popup(app)  # Keep editing: nothing copied, still editing
    assert popup.cancel_button.text() == "Keep editing"
    _click(popup.cancel_button)
    _wait_closed(qtbot, app)
    assert _copies(app, guide) == [] and reader.is_editing() and _focus_in_note(reader)

    popup = _copy_popup(app)  # Save and copy: the edit is saved and copied
    assert popup.confirm_button.text() == "Save and copy"
    _click(popup.confirm_button)
    _wait_closed(qtbot, app)
    [first] = _copies(app, guide)
    assert not reader.is_editing() and _focus_in_note(reader)
    assert "SAVED" in _all_text(app.repo, guide) and "SAVED" in _all_text(app.repo, first)

    _type_in_guide(app, " DROPPED")
    popup = _copy_popup(app)  # Cancel and copy: the edit is dropped, the copy without it
    assert popup.other_button is not None and popup.other_button.text() == "Cancel and copy"
    _click(popup.other_button)
    _wait_closed(qtbot, app)
    [second] = [i for i in _copies(app, guide) if i != first]
    assert not reader.is_editing() and _focus_in_note(reader)
    assert "DROPPED" not in _all_text(app.repo, guide)
    assert "DROPPED" not in _all_text(app.repo, second)
    assert "SAVED" in _all_text(app.repo, second)
    assert reader.notebook_id == guide
