"""Task 7.18: edits update the rows in place, and closing Settings does not open the note
again unless a look setting changed.

Each edit is made with real input (clicks, keys) and the page is then compared with the
same tree drawn from scratch (``NoteView.rebuild``): rows, order, levels, text, marks,
collapse badges, matches, selection and positions. The focus must end up on the row acted
on (CLAUDE.md), and rows that did not change must be the same widgets as before.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format
from notes_helper.core.model import NodeType
from notes_helper.core.study import note_blanks
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader import study_blanks
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.page_rows import Card
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import CONFIRM_DELETE
from notes_helper.ui.side_rail import SETTINGS
from notes_helper.ui.theme import DARK
from screen_fit import needs_window
from test_reader_screen import _lecture

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton
CHAPTER = "Chapter 4 Memory"
HEADING = "1. Key Characteristics of Computer Memory"
LOCATION = "Location"
REFERS = "Refers to whether memory is internal or external"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"
CACHE = "Cache is another form of internal memory"
CAPACITY = "Capacity"
BYTES = "Expressed in bytes or words"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


class Window:
    """The reader in edit mode on the mockup's lecture, behind a focusable "Home" button
    standing in for the rail: a redraw that lost the focus would send it there."""

    def __init__(self, qtbot: QtBot, tmp_path: Path) -> None:
        self.qtbot = qtbot
        self.repo = Repository(connect(tmp_path / "library.db"))
        self.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.settings.setValue(CONFIRM_DELETE.key, False)  # deletes act at once
        self.widget = QWidget()
        row = QHBoxLayout(self.widget)
        self.home = QPushButton("Home")
        self.reader = ReaderScreen(self.repo, tmp_path, settings=self.settings)
        row.addWidget(self.home)
        row.addWidget(self.reader, 1)
        qtbot.addWidget(self.widget)
        self.widget.resize(1500, 800)
        self.widget.show()
        qtbot.waitExposed(self.widget)
        self.widget.activateWindow()
        qtbot.waitUntil(self.widget.isActiveWindow)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        assert self.reader.show_notebook(book.id, self.ids["note"])
        assert self.reader.enter_edit_mode()

    @property
    def view(self) -> NoteView:
        return self.reader.note_view

    @property
    def editor(self) -> NoteEditor:
        editor = self.reader.editor
        assert editor is not None
        return editor

    def row(self, text: str) -> NodeRow:
        row = self.view.row(self.ids[text])
        assert row is not None
        return row

    def click(self, text: str, modifiers: Qt.KeyboardModifier = NONE) -> None:
        """Click the row's text: a plain click starts typing in it, Ctrl+click adds it to
        the selection."""
        row = self.row(text)
        self.view.ensureWidgetVisible(row)
        QTest.mouseClick(row, LEFT, modifiers, row.editor_rect().center().toPoint())

    def select(self, text: str) -> None:
        """Select the row alone, with the focus on it and nothing typed in."""
        self.click(text)
        editor = self.view.editor
        assert editor is not None and editor.hasFocus()
        QTest.keyClick(editor, Qt.Key.Key_Escape)
        assert self.reader.tools.selected_ids() == (self.ids[text],)
        self.assert_on(self.ids[text])

    @property
    def text_editor(self) -> InlineEditor:
        """The inline editor, typed in now."""
        editor = self.view.editor
        assert editor is not None
        return editor

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = NONE) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key, modifiers)

    def assert_on(self, node_id: int, *, typing: bool | None = None) -> None:
        """The focus is on the node's row, or in the text being typed in it."""
        focused = QApplication.focusWidget()
        view = self.view
        editing = view.editing_row
        in_text = focused is not None and focused is view.editor and editing is not None
        if in_text:
            assert editing is not None and editing.node_id == node_id
        else:
            assert isinstance(focused, NodeRow) and focused.node_id == node_id
        if typing is not None:
            assert in_text == typing


def page(view: NoteView) -> list[Sequence[object]]:
    """Everything a student sees of each row, in reading order. A hidden row's geometry
    is whatever it last had: it is not seen."""
    shown: list[Sequence[object]] = []
    for row in view.rows():
        holder = row.parentWidget()
        hidden = row.isHidden()
        shown.append(
            (
                row.node_id,
                type(row).__name__,
                row.kind,
                row.indent,
                row.text,
                row.item.node.style,
                row.marks,
                row.isHidden(),
                row.collapsed,
                row.badge(),
                row.has_children,
                row.changed,
                row.selected,
                row.band.node_id if row.band is not None else None,
                tuple(row.highlights),
                row.current_highlight,
                holder.node_id if isinstance(holder, Card) else None,
                None if hidden else view.row_y(row),
                None if hidden else row.height(),
                None if hidden else row.width(),
                row.text_font.pixelSize(),
            )
        )
    return shown


def assert_matches_rebuild(view: NoteView) -> None:
    """The page as the in-place update left it is the page a full redraw makes."""
    QApplication.processEvents()
    after_edit = page(view)
    widgets = view.rows()
    view.rebuild(view.forest)
    view.set_matches(view.matches, view.current_match)  # as the reader finds again
    QApplication.processEvents()
    assert page(view) == after_edit
    assert all(a is not b for a, b in zip(view.rows(), widgets, strict=True))  # redrawn


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _widgets(view: NoteView) -> dict[int, NodeRow]:
    return {row.node_id: row for row in view.rows()}


# Each command, done in place


def test_typing_changes_only_its_row(window: Window) -> None:
    needs_window(window.widget, 1500, 800)
    before = _widgets(window.view)
    window.click(CACHE)
    QTest.keyClicks(window.text_editor, "s")
    node_id = window.ids[CACHE]
    assert window.editor.tree[node_id].content == CACHE + "s"
    assert _widgets(window.view) == before
    window.assert_on(node_id, typing=True)
    QTest.keyClick(window.text_editor, Qt.Key.Key_Z, CTRL)  # undo the typing: a redraw
    assert window.editor.tree[node_id].content == CACHE
    assert _widgets(window.view) == before
    window.assert_on(node_id, typing=True)
    assert_matches_rebuild(window.view)


def test_indent_and_outdent_keep_the_rows_and_the_focus(window: Window) -> None:
    view = window.view
    before = _widgets(view)
    window.select(CACHE)
    node_id = window.ids[CACHE]
    bar = window.reader.toolbar
    QTest.mouseClick(bar.indent_button, LEFT)
    assert window.editor.tree[node_id].parent_id == window.ids[LINE]
    assert _widgets(view) == before  # every row kept, the indented one placed again
    assert window.row(CACHE).indent > before[window.ids[REGISTERS]].indent - 1
    window.assert_on(node_id)
    assert window.reader.tools.selected_ids() == (node_id,)
    assert_matches_rebuild(view)

    window.select(CACHE)
    QTest.mouseClick(bar.outdent_button, LEFT)
    assert window.editor.tree[node_id].parent_id == window.ids[LOCATION]
    window.assert_on(node_id)
    assert_matches_rebuild(view)


def test_moving_a_block_moves_its_card(window: Window) -> None:
    view = window.view
    before = _widgets(view)
    window.select(CAPACITY)
    node_id = window.ids[CAPACITY]
    window.key(Qt.Key.Key_Up, CTRL | SHIFT)
    heading = window.editor.tree.children(window.ids[HEADING])
    assert [n.id for n in heading][:2] == [node_id, window.ids[LOCATION]]
    assert _widgets(view) == before
    assert view.row_y(window.row(CAPACITY)) < view.row_y(window.row(LOCATION))
    window.assert_on(node_id)
    assert_matches_rebuild(view)


def test_a_multi_node_move_is_one_step_and_keeps_the_selection(window: Window) -> None:
    view = window.view
    window.select(REFERS)
    window.click(CACHE, CTRL)
    ids = (window.ids[REFERS], window.ids[CACHE])
    assert set(window.reader.tools.selected_ids()) == set(ids)
    before = _widgets(view)
    window.key(Qt.Key.Key_Down, CTRL | SHIFT)
    assert set(window.reader.tools.selected_ids()) == set(ids)
    assert _widgets(view) == before
    assert_matches_rebuild(view)
    window.key(Qt.Key.Key_Z, CTRL)  # one undo step takes both back
    location = window.editor.tree.children(window.ids[LOCATION])
    assert [n.content for n in location] == [REFERS, LINE, CACHE]
    assert_matches_rebuild(view)


def test_insert_makes_only_the_new_row(window: Window) -> None:
    view = window.view
    window.select(CACHE)
    before = _widgets(view)
    window.key(Qt.Key.Key_3, CTRL | ALT)  # Insert a block
    (new_id,) = window.reader.tools.selected_ids()
    assert window.editor.tree[new_id].type is NodeType.BLOCK
    after = _widgets(view)
    assert set(after) - set(before) == {new_id}
    assert all(after[i] is before[i] for i in before)
    window.assert_on(new_id, typing=True)
    assert_matches_rebuild(view)


def test_split_and_merge_in_place(window: Window) -> None:
    view = window.view
    node_id = window.ids[CACHE]
    window.click(CACHE)
    editor = view.editor
    assert editor is not None
    cursor = editor.textCursor()
    cursor.setPosition(len("Cache is"))
    editor.setTextCursor(cursor)
    before = _widgets(view)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    tree = window.editor.tree
    assert tree[node_id].content == "Cache is"
    (new_id,) = set(_widgets(view)) - set(before)
    assert tree[new_id].content == " another form of internal memory"
    window.assert_on(new_id, typing=True)
    assert view.editor is not None and view.editor.position == 0
    assert_matches_rebuild(view)

    assert view.edit(new_id, 0)
    QTest.keyClick(view.editor, Qt.Key.Key_Backspace)
    assert window.editor.tree[node_id].content == CACHE
    assert new_id not in window.editor.tree
    window.assert_on(node_id, typing=True)
    assert view.editor is not None and view.editor.position == len("Cache is")
    assert_matches_rebuild(view)


def test_remove_line_and_drop_block_in_place(window: Window) -> None:
    view = window.view
    bar = window.reader.toolbar
    window.select(LINE)
    QTest.mouseClick(bar.delete_button, LEFT)
    item = next(b for b in bar.delete_popover.buttons() if b.text() == "Remove Line")
    QTest.mouseClick(item, LEFT)
    tree = window.editor.tree
    assert window.ids[LINE] not in tree
    assert tree[window.ids[REGISTERS]].parent_id == window.ids[LOCATION]  # promoted
    assert window.row(REGISTERS).indent == window.row(REFERS).indent
    window.assert_on(window.ids[REGISTERS])  # the nearest row below takes the focus
    assert_matches_rebuild(view)

    window.select(LOCATION)
    QTest.mouseClick(bar.delete_button, LEFT)
    item = next(b for b in bar.delete_popover.buttons() if b.text() == "Drop Block")
    QTest.mouseClick(item, LEFT)
    assert window.ids[LOCATION] not in window.editor.tree
    assert view.card(window.ids[LOCATION]) is None
    window.assert_on(window.ids[CAPACITY])
    assert_matches_rebuild(view)


def test_type_and_style_changes_in_place(window: Window) -> None:
    view = window.view
    node_id = window.ids[BYTES]
    window.click(BYTES)
    assert view.edit(node_id, 0)
    QTest.keyClicks(window.text_editor, "# ")  # becomes a heading, a block title in its card
    assert window.editor.tree[node_id].type is NodeType.HEADING
    window.assert_on(node_id, typing=True)
    assert_matches_rebuild(view)

    window.select(CACHE)
    before = _widgets(view)
    window.key(Qt.Key.Key_B, CTRL)  # bold over the whole row
    cache = window.editor.tree[window.ids[CACHE]]
    assert any(mark.format is Format.BOLD for mark in cache.marks)
    assert _widgets(view) == before
    window.assert_on(window.ids[CACHE])
    assert_matches_rebuild(view)


def test_undo_and_redo_after_in_place_edits(window: Window) -> None:
    view = window.view
    node_id = window.ids[CACHE]
    window.select(CACHE)
    bar = window.reader.toolbar
    QTest.mouseClick(bar.indent_button, LEFT)
    window.key(Qt.Key.Key_Up, CTRL | SHIFT)
    after = page(view)
    before = _widgets(view)
    window.key(Qt.Key.Key_Z, CTRL)
    window.key(Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].parent_id == window.ids[LOCATION]
    assert _widgets(view) == before
    window.assert_on(node_id)
    assert_matches_rebuild(view)
    window.key(Qt.Key.Key_Y, CTRL)
    window.key(Qt.Key.Key_Y, CTRL)
    assert window.editor.tree[node_id].parent_id == window.ids[LINE]
    window.assert_on(node_id)
    QApplication.processEvents()
    assert page(view) == after
    assert_matches_rebuild(view)


# What follows the rows


def test_collapsed_nodes_and_their_badges_follow_an_edit(window: Window) -> None:
    view = window.view
    view.collapse(window.ids[LOCATION])
    window.select(CAPACITY)
    window.key(Qt.Key.Key_Up, CTRL | SHIFT)  # past the collapsed block
    assert window.ids[LOCATION] in view.collapsed
    assert window.row(LOCATION).badge()
    assert view.is_hidden(window.ids[CACHE]) and window.row(CACHE).isHidden()
    window.assert_on(window.ids[CAPACITY])
    assert_matches_rebuild(view)


def test_a_badge_counts_again_when_an_edit_changes_what_it_hides(window: Window) -> None:
    view = window.view
    view.collapse(window.ids[LINE])  # hides REGISTERS: one row
    assert window.row(LINE).badge()
    badge = window.row(LINE).badge()
    window.select(CACHE)
    QTest.mouseClick(window.reader.toolbar.indent_button, LEFT)  # under the collapsed line
    assert window.editor.tree[window.ids[CACHE]].parent_id == window.ids[LINE]
    if window.ids[LINE] in view.collapsed:
        assert window.row(LINE).badge() != badge  # now hides two
    assert_matches_rebuild(view)


def test_search_matches_and_changed_marks_follow_an_edit(window: Window) -> None:
    view = window.view
    window.reader.search.setText("memory")
    assert view.matches
    window.select(CACHE)
    QTest.mouseClick(window.reader.toolbar.indent_button, LEFT)
    assert any(m.node_id == window.ids[CACHE] for m in view.matches)
    assert window.ids[CACHE] in view.marked_ids()
    assert window.row(CACHE).changed
    assert_matches_rebuild(view)


def test_a_hoisted_branch_is_edited_in_place(window: Window) -> None:
    view = window.view
    assert view.set_hoist(window.ids[LOCATION])
    before = _widgets(view)
    window.select(CACHE)
    QTest.mouseClick(window.reader.toolbar.indent_button, LEFT)
    assert view.hoist == window.ids[LOCATION]
    assert _widgets(view) == before
    window.assert_on(window.ids[CACHE])
    assert_matches_rebuild(view)


def test_many_new_rows_keep_the_rows_there_were(window: Window) -> None:
    """However many rows an edit adds, those there were are kept (since task 9.10 the new
    ones are made only near the view)."""
    view = window.view
    window.select(CACHE)
    before = _widgets(view)
    QApplication.clipboard().setText("\n".join(f"Pasted {n}" for n in range(300)))
    window.key(Qt.Key.Key_F2)
    window.key(Qt.Key.Key_End, CTRL)
    window.key(Qt.Key.Key_V, CTRL)
    assert len(view.shown_ids()) >= len(before) + 299
    assert len(view.made_ids()) < len(before) + 200
    assert all(view.row(i) is row for i, row in before.items())
    assert_matches_rebuild(view)


def test_study_blanks_are_found_once_per_tree(
    window: Window, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def counted(forest: object) -> object:
        calls.append(1)
        return note_blanks(forest)  # type: ignore[arg-type]

    monkeypatch.setattr(study_blanks, "note_blanks", counted)
    reader = window.reader
    reader.save_edits()
    calls.clear()
    notebook = window.repo.list_notebooks()[0]
    reader.reload_note()
    assert reader.notebook_id == notebook.id
    for _ in range(3):
        reader.note_view.blanks.study_keys()
    assert len(calls) == 1


# Closing Settings


@pytest.fixture
def main_window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(win)
    win.resize(1500, 800)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(win.isActiveWindow)
    return win


def _reading(qtbot: QtBot, window: MainWindow) -> tuple[ReaderScreen, NodeRow]:
    """A long note being read, scrolled down, with the focus on a row in view."""
    assert window.notebooks_screen is not None
    repo = window.notebooks_screen.repo
    book = repo.create_notebook("Computer")
    note = repo.create_note(book.id, "Chapter 4")
    chapter = repo.add_node(note.id, NodeType.CHAPTER, "Chapter 4", source_page=1)
    for n in range(80):
        repo.add_node(note.id, NodeType.LINE, f"Line {n}", parent_id=chapter.id, source_page=1)
    window.open_notebook(book.id, note.id)
    reader = window.reader
    assert reader is not None
    view = reader.note_view
    bar = view.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 300)
    qtbot.wait(200)
    bar.setValue(300)
    row = view.row_at_top()
    assert row is not None
    row = view.neighbour(row.node_id, 2)
    assert row is not None
    QTest.mouseClick(row, LEFT, NONE, row.editor_rect().center().toPoint())
    assert row.hasFocus()
    return reader, row


def _toggle_settings(window: MainWindow) -> None:
    rail = window.side_rail
    assert rail is not None
    QTest.mouseClick(rail.button(SETTINGS), LEFT)


def test_closing_settings_with_nothing_changed_goes_back_as_it_was(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    reader, row = _reading(qtbot, main_window)
    view = reader.note_view
    rows = view.rows()
    scroll = view.verticalScrollBar().value()
    sidebar_open = reader.sidebar.is_open

    _toggle_settings(main_window)
    assert main_window.settings_shown()
    main_window.settings_screen.show_category("reader")  # type: ignore[union-attr]
    _toggle_settings(main_window)

    assert main_window.current_page() is reader
    assert view.rows() == rows  # the same widgets: nothing was drawn again
    assert view.verticalScrollBar().value() == scroll
    assert reader.sidebar.is_open == sidebar_open
    assert QApplication.focusWidget() is row


def test_closing_settings_after_a_look_change_keeps_the_rows(
    qtbot: QtBot, main_window: MainWindow
) -> None:
    reader, row = _reading(qtbot, main_window)
    view = reader.note_view
    rows = view.rows()
    size = row.text_font.pixelSize()
    top = view.row_at_top()
    assert top is not None

    _toggle_settings(main_window)
    main_window.prefs.set(store.TEXT_SIZE, main_window.prefs.get(store.TEXT_SIZE) + 4)
    _toggle_settings(main_window)

    assert main_window.current_page() is reader
    new_rows = view.rows()
    # Cleanup v2 item 2: the rows took the new size in place; nothing is drawn again.
    assert all(a is b for a, b in zip(new_rows, rows, strict=True))
    assert new_rows[0].text_font.pixelSize() > size or new_rows[1].text_font.pixelSize() > size

    def at_saved_place() -> bool:
        again = view.row_at_top()
        return again is not None and again.node_id == top.node_id

    qtbot.waitUntil(at_saved_place)
    focused = QApplication.focusWidget()
    assert focused is view or (focused is not None and view.isAncestorOf(focused))

    # The next time, with nothing changed, nothing is drawn again.
    rows = view.rows()
    _toggle_settings(main_window)
    _toggle_settings(main_window)
    assert view.rows() == rows
