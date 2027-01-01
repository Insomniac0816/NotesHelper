"""Links between notes (task 9.9) in the app's window, with the real mouse and keys: making a link,
its look and its one piece, following it and coming back, the list of links to a heading, a
heading that is deleted and comes back, and where the keyboard is after each."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt, QTimer
from PySide6.QtGui import QHelpEvent, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QToolTip, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.links import BROKEN_TEXT
from notes_helper.core.marks import Format, Link, Mark, link_marks
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.link_picker import (
    NO_MATCH_TEXT,
    NONE_HERE_TEXT,
    OTHERS,
    THIS_NOTE,
    THIS_NOTEBOOK,
    LinkPicker,
)
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.backlinks import BacklinksPanel
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import DARK, current_tokens

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> None:
    apply_theme(qapp, DARK)


class App:
    """The window with two notebooks. Computers: "Cache" (open) and "Memory"; Networks:
    "Signals". ``ids``: rows by text."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot = qtbot
        self.repo = Repository(connect(folder / "library.db"))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        prefs = AppSettings(settings)
        self.book = self.repo.create_notebook("Computers").id
        self.other = self.repo.create_notebook("Networks").id
        self.ids: dict[str, int] = {}
        self.cache = self.repo.create_note(self.book, "Cache").id
        self.memory = self.repo.create_note(self.book, "Memory").id
        self.signals = self.repo.create_note(self.other, "Signals").id
        self.add(self.cache, NodeType.BLOCK, "Cache size")
        self.add(self.cache, NodeType.LINE, "A cache is small", "Cache size")
        self.add(self.cache, NodeType.LINE, "It holds copies of blocks", "Cache size")
        self.add(self.cache, NodeType.BLOCK, "Mapping")
        self.add(self.memory, NodeType.BLOCK, "Capacity and word length")
        self.add(self.memory, NodeType.LINE, "Expressed in bytes", "Capacity and word length")
        self.add(self.signals, NodeType.HEADING, "Capacity of a channel")
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", folder / "library", prefs=prefs),
            notebooks_screen=NotebooksScreen(self.repo, folder / "library", settings=settings),
            prefs=prefs,
        )
        qtbot.addWidget(self.window)
        self.window.resize(1500, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.open(self.book, self.cache)

    def add(self, note: int, kind: NodeType, text: str, parent: str | None = None) -> int:
        parent_id = self.ids[parent] if parent else None
        self.ids[text] = self.repo.add_node(note, kind, text, parent_id=parent_id).id
        return self.ids[text]

    def linked(self, note: int, before: str, title: str, parent: str | None = None) -> int:
        """A line of ``note`` with a link to the row ``title``."""
        marks = (Mark(len(before), len(before + title), Link(self.ids[title])),)
        parent_id = self.ids[parent] if parent else None
        text = before + title
        node = self.repo.add_node(note, NodeType.LINE, text, parent_id=parent_id, marks=marks)
        self.ids[text] = node.id
        return node.id

    def open(self, book: int, note: int) -> None:
        self.window.open_notebook(book, note)
        self.reader.reload_note()
        QTest.qWait(20)

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    @property
    def view(self) -> NoteView:
        return self.reader.note_view

    @property
    def box(self) -> InlineEditor:
        box = self.view.editor
        assert box is not None
        return box

    @property
    def picker(self) -> LinkPicker:
        picker = self.box.links
        assert picker is not None and picker.isVisible()
        return picker

    def row(self, node_id: int) -> NodeRow:
        row = self.view.row(node_id)
        assert row is not None
        return row

    def node(self, node_id: int) -> tuple[str, list[tuple[str, int]]]:
        """The row as shown: its text, and its links as (title, target)."""
        node = self.row(node_id).item.node
        return node.content, [(node.content[s:e], to) for s, e, to in link_marks(node.marks)]

    def focused(self) -> QWidget:
        focused = QApplication.focusWidget()
        assert focused is not None
        return focused

    def keys(self, text: str) -> None:
        QTest.keyClicks(self.focused(), text)

    def key(self, key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
        QTest.keyClick(self.focused(), key, mods)

    def type_in(self, node_id: int) -> None:
        if not self.reader.is_editing():
            assert self.reader.enter_edit_mode()
        assert self.view.edit(node_id)

    def link_spot(self, node_id: int) -> QPoint:
        """The middle of the first link of the row."""
        row = self.row(node_id)
        start, end, _ = link_marks(row.marks)[0]
        self.view.ensureWidgetVisible(row)
        return row.span_rect(start, end - start).center().toPoint()

    def click_link(self, node_id: int, mods: Qt.KeyboardModifier = NONE) -> None:
        QTest.mouseClick(self.row(node_id), LEFT, mods, self.link_spot(node_id))
        QTest.qWait(20)

    def panel(self, node_id: int) -> BacklinksPanel:
        panel = self.row(node_id).panel
        assert isinstance(panel, BacklinksPanel) and panel.isVisible()
        return panel

    def assert_on(self, node_id: int) -> None:
        """The keyboard is on this row, and the row is in view."""
        assert self.focused() is self.row(node_id)
        assert self.view.node_in_view(node_id)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    made = App(qtbot, tmp_path)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()


SMALL = "A cache is small"
CAPACITY = "Capacity and word length"
CHANNEL = "Capacity of a channel"


def make_link(app: App) -> int:
    """ " see Capacity and word length" typed at the end of a line, with the keys."""
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    app.keys(" see [[capac")
    app.key(Key.Key_Return)
    return node_id


# Making a link


def test_brackets_open_the_list_and_enter_puts_the_link_in(app: App) -> None:
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    app.keys(" see [[")
    assert [t.title for t in app.picker.targets] == ["Cache size", "Mapping", CAPACITY]
    assert app.picker.entries.lines == [THIS_NOTE, THIS_NOTEBOOK]  # nothing typed: no others
    app.keys("capac")
    assert [t.title for t in app.picker.targets] == [CAPACITY, CHANNEL]
    assert app.focused() is app.box  # the keyboard never left the row
    app.key(Key.Key_Down)
    app.key(Key.Key_Down)  # round to the first
    app.key(Key.Key_Return)
    assert app.box.links is None
    assert app.node(node_id) == (f"{SMALL} see {CAPACITY}", [(CAPACITY, app.ids[CAPACITY])])
    assert app.focused() is app.box
    app.keys(" too")  # no part of the link
    assert app.node(node_id) == (f"{SMALL} see {CAPACITY} too", [(CAPACITY, app.ids[CAPACITY])])


def test_undo_takes_the_link_back_to_what_was_typed(app: App) -> None:
    node_id = make_link(app)
    app.key(Key.Key_Z, CTRL)
    assert app.node(node_id) == (f"{SMALL} see [[capac", [])
    app.key(Key.Key_Y, CTRL)
    assert app.node(node_id)[1] == [(CAPACITY, app.ids[CAPACITY])]


def test_other_notebooks_show_only_for_what_is_typed(app: App) -> None:
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    app.keys("[[ ")
    assert OTHERS not in app.picker.entries.lines
    app.keys("signals")  # the note's name finds its rows too
    assert app.picker.entries.lines == [OTHERS]
    for _ in "signals":
        app.key(Key.Key_Backspace)
    assert OTHERS not in app.picker.entries.lines
    app.keys("chan")
    app.key(Key.Key_Return)
    assert app.node(node_id)[1] == [(CHANNEL, app.ids[CHANNEL])]


def test_a_cut_group_says_how_many_more_and_the_line_is_no_choice(app: App) -> None:
    for number in range(30):
        app.add(app.memory, NodeType.BLOCK, f"Part {number}")
    late = app.repo.create_note(app.book, "Late").id
    app.add(late, NodeType.BLOCK, "Part of the end")
    app.type_in(app.ids[SMALL])
    app.keys("[[")
    entries = app.picker.entries
    assert entries.lines == [THIS_NOTE, THIS_NOTEBOOK, "25 more, keep typing"]
    assert entries.targets[-1].title == "Part of the end"  # the long note does not hide it
    app.key(Key.Key_Up)  # round to the last: the line under it is in view
    assert app.picker.current is entries.targets[-1]
    QTest.qWait(20)
    end = QRect(0, entries.height() - 10, entries.width(), 10)
    assert entries.visibleRegion().contains(end.center())
    QTest.mouseClick(entries, LEFT, NONE, end.center())
    assert app.box.links is not None and app.focused() is app.box
    app.keys("part 29")
    assert [t.title for t in app.picker.targets] == ["Part 29"]
    assert app.picker.entries.lines == [THIS_NOTEBOOK]


def test_an_empty_list_says_why(app: App) -> None:
    alone = app.repo.create_notebook("Alone").id
    note = app.repo.create_note(alone, "Only").id
    row = app.add(note, NodeType.LINE, "Just a line")
    app.open(alone, note)
    app.type_in(row)
    app.keys("[[")
    assert app.picker.entries.lines == [NONE_HERE_TEXT]
    app.keys("zzz")
    assert app.picker.entries.lines == [NO_MATCH_TEXT]


def test_a_click_picks_from_the_list(app: App) -> None:
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    app.keys("[[capac")
    entries = app.picker.entries
    QTest.mouseClick(entries, LEFT, NONE, entries.rects[1].center())
    assert app.node(node_id)[1] == [(CHANNEL, app.ids[CHANNEL])]
    assert app.focused() is app.box


def test_the_key_opens_the_list_and_selected_text_is_looked_for(app: App) -> None:
    node_id = app.ids["It holds copies of blocks"]
    app.type_in(node_id)
    app.key(Key.Key_K, CTRL)
    assert len(app.picker.targets) == 3
    app.keys("mapp")
    app.key(Key.Key_Return)
    assert app.node(node_id) == (
        "It holds copies of blocksMapping",
        [("Mapping", app.ids["Mapping"])],
    )
    app.type_in(app.ids[SMALL])
    app.key(Key.Key_Home)
    app.key(Key.Key_Right)
    app.key(Key.Key_Right)
    for _ in "cache":
        app.key(Key.Key_Right, SHIFT)
    app.key(Key.Key_K, CTRL)
    current = app.picker.current
    assert current is not None and current.title == "Cache size"
    assert len(app.picker.targets) == 2  # and "Mapping", as the note is called Cache
    app.key(Key.Key_Escape)
    assert app.box.links is None


def test_the_format_menu_has_it(app: App) -> None:
    app.type_in(app.ids[SMALL])
    app.reader.toolbar.link_action.trigger()
    app.qtbot.waitUntil(lambda: app.box.links is not None)
    assert app.focused() is app.box


def test_escape_leaves_the_text_and_enter_then_splits_as_ever(app: App) -> None:
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    app.keys(" [[capac")
    app.key(Key.Key_Escape)
    assert app.box.links is None
    assert app.view.editing_row is not None  # still typing
    app.keys("i")
    assert app.box.links is None
    assert app.node(node_id) == (f"{SMALL} [[capaci", [])
    app.key(Key.Key_K, CTRL)  # the same brackets again
    assert len(app.picker.targets) == 2
    app.keys("zzz")
    assert app.picker.targets == []
    app.key(Key.Key_Return)  # nothing to pick
    assert app.box.links is None and app.view.editing_row.node_id != node_id


def test_backspace_over_the_brackets_closes_the_list(app: App) -> None:
    app.type_in(app.ids[SMALL])
    app.keys("[[")
    app.key(Key.Key_Backspace)
    assert app.box.links is None


def test_pinyin_brackets_open_the_list_too(app: App) -> None:
    node_id = app.ids[SMALL]
    app.type_in(node_id)
    for char in "\u3010\u3010capac":
        event = QInputMethodEvent()
        event.setCommitString(char)
        QApplication.sendEvent(app.box, event)
    assert len(app.picker.targets) == 2
    app.key(Key.Key_Return)
    assert app.node(node_id) == (SMALL + CAPACITY, [(CAPACITY, app.ids[CAPACITY])])


def test_the_list_closes_as_the_focus_leaves_the_row(app: App) -> None:
    app.type_in(app.ids[SMALL])
    app.keys("[[")
    app.reader.search.setFocus()
    assert app.box.links is None


def test_the_list_opens_above_a_row_at_the_bottom(app: App) -> None:
    for number in range(60):
        app.add(app.cache, NodeType.LINE, f"Line {number}")
    app.open(app.book, app.cache)
    app.type_in(app.ids["Line 59"])
    app.keys("[[")
    QTest.qWait(20)
    picker = app.picker.geometry()
    cursor = QRect(app.box.mapTo(app.window, QPoint(0, 0)), app.box.size())
    assert app.window.rect().contains(picker)
    assert not picker.intersects(cursor)


def test_no_list_in_code_or_a_caption(app: App) -> None:
    app.type_in(app.ids[SMALL])
    app.reader.text_tools.toggle_format(Format.CODE)
    app.keys("a[[")
    assert app.box.links is None


# One piece


def test_backspace_takes_the_whole_link_and_undo_brings_it_back(app: App) -> None:
    node_id = make_link(app)
    app.key(Key.Key_Backspace)
    assert app.node(node_id) == (f"{SMALL} see ", [])
    app.key(Key.Key_Z, CTRL)
    assert app.node(node_id)[1] == [(CAPACITY, app.ids[CAPACITY])]


def test_the_cursor_steps_over_a_link(app: App) -> None:
    node_id = make_link(app)
    end = len(app.node(node_id)[0])
    start = end - len(CAPACITY)
    app.key(Key.Key_Left)
    assert app.box.position == start
    app.key(Key.Key_Right)
    assert app.box.position == end
    app.key(Key.Key_Left, SHIFT)
    assert app.box.textCursor().selectedText() == CAPACITY
    app.key(Key.Key_Left)
    app.keys("x")
    assert app.node(node_id) == (f"{SMALL} see x{CAPACITY}", [(CAPACITY, app.ids[CAPACITY])])
    app.key(Key.Key_Delete)
    assert app.node(node_id) == (f"{SMALL} see x", [])


def test_a_new_title_shows_in_the_link_as_it_is_typed(app: App) -> None:
    node_id = app.linked(app.cache, "See ", "Mapping")
    app.open(app.book, app.cache)
    app.type_in(app.ids["Mapping"])
    app.keys(" functions")
    assert app.node(node_id) == (
        "See Mapping functions",
        [("Mapping functions", app.ids["Mapping"])],
    )
    app.key(Key.Key_Z, CTRL)
    assert app.node(node_id)[0] == "See Mapping"


# Its look


def look_of(app: App, node_id: int) -> tuple[str, bool, bool]:
    row = app.row(node_id)
    layout, _ = row._text_layout(row._text_width(row.width()))
    spans = layout.formats()  # kept: Qt's own list goes with it
    look = spans[0].format
    return look.foreground().color().name(), look.fontUnderline(), look.fontStrikeOut()


def test_a_link_is_accent_and_a_broken_one_struck_through(app: App) -> None:
    node_id = app.linked(app.cache, "See ", "Mapping")
    app.open(app.book, app.cache)
    tokens = current_tokens()
    assert look_of(app, node_id) == (tokens.accent, True, False)
    app.type_in(node_id)
    app.view.close_editor()
    app.view.select_nodes([app.ids["Mapping"]])
    assert app.reader.editor is not None
    app.reader.editor.drop_blocks([app.ids["Mapping"]])
    assert look_of(app, node_id) == (tokens.text_muted, False, True)
    app.reader.editing.undo()
    assert look_of(app, node_id) == (tokens.accent, True, False)


def test_a_deleted_heading_breaks_the_link_until_undo_after_the_save(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.memory)
    app.type_in(app.ids[CAPACITY])
    assert app.reader.editor is not None
    app.reader.editor.drop_blocks([app.ids[CAPACITY]])
    app.reader.open_note(app.cache)
    assert look_of(app, node_id)[2]
    app.click_link(node_id)  # nothing happens
    assert app.reader.note_id == app.cache and not app.reader.link_notice.isVisible()
    app.reader.open_note(app.memory)
    assert app.reader.enter_edit_mode()
    app.key(Key.Key_Z, CTRL)
    app.reader.open_note(app.cache)
    assert not look_of(app, node_id)[2]
    app.click_link(node_id)
    assert app.reader.note_id == app.memory


def tip_at(widget: QWidget, at: QPoint) -> str:
    QToolTip.hideText()
    event = QHelpEvent(QEvent.Type.ToolTip, at, widget.mapToGlobal(at))
    QApplication.sendEvent(widget, event)
    return QToolTip.text()


def test_the_tip_says_where_a_link_goes(app: App) -> None:
    far = app.linked(app.cache, "See ", CAPACITY)
    near = app.linked(app.cache, "And ", "Mapping")
    app.open(app.book, app.cache)
    assert tip_at(app.row(far), app.link_spot(far)) == "Computers \u203a Memory"
    assert tip_at(app.row(near), app.link_spot(near)) == "In this note"
    app.repo.delete_note(app.memory)
    app.reader.links.refresh_links()
    assert tip_at(app.row(far), app.link_spot(far)) == BROKEN_TEXT


# Following


def test_a_click_while_reading_goes_there_and_the_strip_comes_back(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.cache)
    app.click_link(node_id)
    assert app.reader.note_id == app.memory
    app.assert_on(app.ids[CAPACITY])
    assert app.reader.link_notice.isVisible()
    assert app.reader.link_button.text() == "Back to Cache"
    QTest.mouseClick(app.reader.link_button, LEFT)
    assert app.reader.note_id == app.cache
    app.assert_on(node_id)
    assert not app.reader.link_notice.isVisible()


def test_a_link_to_another_notebook_and_back_with_the_keyboard(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CHANNEL)
    app.open(app.book, app.cache)
    app.view.focus_row(app.row(node_id))
    app.key(Key.Key_Return, CTRL)
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.signals)
    app.assert_on(app.ids[CHANNEL])
    app.reader.link_button.setFocus()
    app.key(Key.Key_Return)
    assert (app.reader.notebook_id, app.reader.note_id) == (app.book, app.cache)
    app.assert_on(node_id)


def test_a_link_in_the_same_note_opens_what_hides_it(app: App) -> None:
    inner = app.add(app.cache, NodeType.BLOCK, "Direct mapping", "Mapping")
    node_id = app.linked(app.cache, "See ", "Direct mapping")
    app.open(app.book, app.cache)
    app.view.collapse(app.ids["Mapping"])
    app.click_link(node_id)
    app.assert_on(inner)
    assert app.reader.link_button.text() == "Back to the link"
    QTest.mouseClick(app.reader.link_notice.dismiss_button, LEFT)
    assert not app.reader.link_notice.isVisible()
    assert app.view.isAncestorOf(app.focused())


def test_two_links_after_each_other_come_back_one_by_one(app: App) -> None:
    first = app.linked(app.cache, "See ", CAPACITY)
    second = app.linked(app.memory, "See ", CHANNEL)
    app.open(app.book, app.cache)
    app.click_link(first)
    app.click_link(second)
    assert app.reader.note_id == app.signals
    assert app.reader.link_button.text() == "Back to Memory"
    QTest.mouseClick(app.reader.link_button, LEFT)
    app.assert_on(second)
    assert app.reader.link_button.text() == "Back to Cache"
    QTest.mouseClick(app.reader.link_button, LEFT)
    app.assert_on(first)


def test_opening_a_note_another_way_forgets_the_way_back(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.cache)
    app.click_link(node_id)
    app.reader.open_note(app.cache)
    assert not app.reader.link_notice.isVisible()


def test_a_drag_over_a_link_selects_its_text(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.cache)
    row, start = app.row(node_id), app.link_spot(node_id)
    QTest.mousePress(row, LEFT, NONE, start)
    for step in range(1, 6):
        QTest.mouseMove(row, start - QPoint(step * 8, 0))
        QApplication.processEvents()
    if not app.view.text_select.active:
        pytest.skip("no real pointer moves here")
    QTest.mouseRelease(row, LEFT, NONE, start - QPoint(40, 0))
    QTest.qWait(20)
    assert app.reader.note_id == app.cache


def test_ctrl_click_while_editing_saves_and_goes_there(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.cache)
    app.type_in(app.ids[SMALL])
    app.keys("!")
    app.click_link(node_id)  # without Ctrl: the row is edited
    assert app.view.editing_row is app.row(node_id)
    app.type_in(app.ids[SMALL])
    app.click_link(node_id, CTRL)
    assert app.reader.note_id == app.memory
    app.assert_on(app.ids[CAPACITY])
    found = app.repo.get_node(app.ids[SMALL])
    assert found is not None and found.content == SMALL + "!"


def test_ctrl_click_in_the_row_being_typed_in(app: App) -> None:
    node_id = make_link(app)
    box = app.box
    start, _, _ = link_marks(box.marks)[0]
    cursor = box.textCursor()
    cursor.setPosition(start)
    spot = box.cursorRect(cursor).center() + QPoint(20, 0)
    assert "Ctrl+click to open" in tip_at(box.viewport(), spot) or "Cmd" in QToolTip.text()
    QTest.mouseClick(box.viewport(), LEFT, CTRL, spot)
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.memory)
    QTest.mouseClick(app.reader.link_button, LEFT)
    app.assert_on(node_id)


def test_ctrl_enter_while_typing_in_a_new_row_and_back(app: App) -> None:
    """The row was not saved yet: the way back finds it under its real id."""
    app.type_in(app.ids[SMALL])
    app.key(Key.Key_Return)
    app.keys("New [[capac")
    app.key(Key.Key_Return)
    app.key(Key.Key_Return, CTRL)
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.memory)
    QTest.mouseClick(app.reader.link_button, LEFT)
    row = app.focused()
    assert isinstance(row, NodeRow) and row.text == f"New {CAPACITY}"


def in_menu(act: Callable[[QMenu], None]) -> list[str]:
    """Do ``act`` in the menu that opens next, and return its entries."""
    seen: list[str] = []

    def run() -> None:
        menu = QApplication.activePopupWidget()
        if not isinstance(menu, QMenu):
            QTimer.singleShot(20, run)
            return
        seen.extend(action.text() for action in menu.actions())
        act(menu)

    QTimer.singleShot(20, run)
    return seen


def test_several_links_in_a_row_ask_which(app: App) -> None:
    text = f"{CAPACITY} or {CHANNEL}"
    marks = (
        Mark(0, len(CAPACITY), Link(app.ids[CAPACITY])),
        Mark(len(CAPACITY) + 4, len(text), Link(app.ids[CHANNEL])),
    )
    node_id = app.repo.add_node(app.cache, NodeType.LINE, text, marks=marks).id
    app.open(app.book, app.cache)
    app.view.focus_row(app.row(node_id))

    def choose(menu: QMenu) -> None:
        QTest.keyClick(menu, Key.Key_Down)
        QTest.keyClick(menu, Key.Key_Return)

    seen = in_menu(choose)
    app.key(Key.Key_Return, CTRL)
    assert len(seen) == 2
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.signals)


# Links to a heading


def test_the_chip_opens_the_list_and_a_click_goes_to_the_row(app: App) -> None:
    near = app.linked(app.memory, "Near ", CAPACITY)
    app.linked(app.cache, "Next ", CAPACITY)
    far = app.linked(app.signals, "Far ", CAPACITY)
    app.open(app.book, app.memory)
    row = app.row(app.ids[CAPACITY])
    panel = app.panel(app.ids[CAPACITY])
    assert panel.chip.text() == "3 links" and not panel.is_open
    before = row.height()
    QTest.mouseClick(panel.chip, LEFT)
    assert panel.is_open and row.height() > before
    assert [e.link.node_id for e in panel.entries if e.link][::2] == [near, far]
    assert panel.entries[2].accessibleName() == f"Networks \u203a Signals: Far {CAPACITY}"
    assert app.focused() is panel.entries[0]
    QTest.mouseClick(panel.entries[2], LEFT)
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.signals)
    app.assert_on(far)
    QTest.mouseClick(app.reader.link_button, LEFT)
    app.assert_on(app.ids[CAPACITY])


def test_the_list_with_the_keyboard(app: App) -> None:
    app.linked(app.memory, "Near ", CAPACITY)
    second = app.linked(app.cache, "Next ", CAPACITY)
    app.open(app.book, app.memory)
    heading = app.ids[CAPACITY]
    app.view.focus_row(app.row(heading))
    app.key(Key.Key_Return, CTRL)
    panel = app.panel(heading)
    assert app.focused() is panel.entries[0]
    app.key(Key.Key_Escape)
    assert not panel.is_open
    app.assert_on(heading)
    app.key(Key.Key_Return, CTRL)
    app.key(Key.Key_Down)
    app.key(Key.Key_Return)
    app.qtbot.waitUntil(lambda: app.reader.note_id == app.cache)
    app.assert_on(second)


def test_a_new_link_shows_under_its_heading_at_once(app: App) -> None:
    app.type_in(app.ids[SMALL])
    app.keys(" [[mapp")
    app.key(Key.Key_Return)
    assert app.panel(app.ids["Mapping"]).chip.text() == "1 link"
    app.key(Key.Key_Z, CTRL)
    assert app.row(app.ids["Mapping"]).panel is None
    assert app.focused() is app.box


def test_the_equation_editor_gives_the_chip_its_place_back(app: App) -> None:
    app.linked(app.cache, "See ", "Mapping")
    app.open(app.book, app.cache)
    assert app.reader.enter_edit_mode()
    heading = app.ids["Mapping"]
    assert app.view.equations.new_equation(heading)
    assert app.row(heading).panel is app.view.equations.equation_editor
    app.key(Key.Key_Escape)
    assert app.panel(heading).chip.isVisible()


def test_many_links_show_a_few_and_then_all(app: App) -> None:
    for number in range(20):
        app.linked(app.cache, f"Line {number} ", CAPACITY)
    app.open(app.book, app.memory)
    panel = app.panel(app.ids[CAPACITY])
    QTest.mouseClick(panel.chip, LEFT)
    assert len(panel.entries) == 9 and panel.entries[-1].text() == "Show all 20"
    QTest.mouseClick(panel.entries[-1], LEFT)
    assert len(panel.entries) == 20 and app.focused() is panel.entries[8]


def test_study_mode_covers_a_link_and_has_no_chip(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    text, _ = app.repo.get_node(node_id).content, None  # type: ignore[union-attr]
    app.linked(app.cache, "And ", "Mapping")
    hidden = tuple(
        Mark(4, len(text), kind)
        for kind in (Format.HIGHLIGHT_YELLOW, Format.HIDDEN, Link(app.ids[CAPACITY]))
    )
    app.repo.update_node(node_id, marks=hidden)
    app.open(app.book, app.cache)
    assert app.panel(app.ids["Mapping"])
    app.reader.study_button.click()
    row = app.row(node_id)
    assert row.study is not None and app.row(app.ids["Mapping"]).panel is None
    middle = row.height() / 2
    assert {row.link_at(QPointF(x, middle)) for x in range(0, row.width(), 6)} == {None}
    app.reader.study_button.click()
    assert app.panel(app.ids["Mapping"])


def test_a_version_has_no_chip(app: App) -> None:
    app.linked(app.memory, "Near ", CAPACITY)
    version = app.repo.add_version(app.memory)
    app.open(app.book, app.memory)
    heading = app.ids[CAPACITY]
    assert app.panel(heading)
    assert app.reader.versions.view_version(version.id)
    assert app.row(heading).panel is None
    app.reader.versions.view_current()
    assert app.panel(heading)


def test_a_link_in_an_old_version_goes_to_the_note(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    version = app.repo.add_version(app.cache)
    app.open(app.book, app.cache)
    assert app.reader.versions.view_version(version.id)
    app.click_link(node_id)
    assert app.reader.note_id == app.memory


def test_undo_kept_from_before_goes_on_after_a_rename_in_another_note(app: App) -> None:
    make_link(app)
    assert app.reader.save_edits()
    app.open(app.book, app.memory)
    app.type_in(app.ids[CAPACITY])
    app.keys("s")
    app.reader.open_note(app.cache)
    assert app.node(app.ids[SMALL])[0] == f"{SMALL} see {CAPACITY}s"
    assert app.reader.enter_edit_mode()
    assert app.reader.editor is not None and app.reader.editor.can_undo
    app.key(Key.Key_Z, CTRL)
    assert app.node(app.ids[SMALL]) == (f"{SMALL} see [[capac", [])


def test_the_keys_are_on_the_shortcuts_card_and_clash_with_nothing() -> None:
    assert shortcuts.shortcut("link").keys == ("Ctrl+K",)
    assert shortcuts.shortcut("follow_link").keys[0] == "Ctrl+Return"
    assert shortcuts.default_clashes() == []


def test_pointer_is_a_hand_over_a_link_only(app: App) -> None:
    node_id = app.linked(app.cache, "See ", CAPACITY)
    app.open(app.book, app.cache)
    row = app.row(node_id)
    assert row.link_at(QPointF(app.link_spot(node_id))) == app.ids[CAPACITY]
    assert row.link_at(QPointF(row.span_rect(0, 3).center())) is None
    assert row.link_at(QPointF(row.width() - 5, row.height() / 2)) is None
