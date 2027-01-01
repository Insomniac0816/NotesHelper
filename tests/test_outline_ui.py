"""The outline in the reader's sidebar (task 6.3).

Checks the "Done when" list: the outline shows only chapters and headings, nested as in the
note, folding out under the open note's title; clicking an entry scrolls to it, and Focus
on section puts focus mode on it; edits to headings show without reopening the note; the
outline is fully usable from the keyboard. Also: the ⋮ menu toggle, the section in view,
the sidebar collapsed, PDF only, the state kept between runs, the wording shared with focus
mode, and the connector lines drawn in the border colour.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QGuiApplication, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.outline_control import OUTLINE_KEYS
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.row_menus import FOCUS_ON_TEXT
from notes_helper.ui.reader.sidebar_outline import FOCUS_TEXT, SidebarOutline
from notes_helper.ui.theme import DARK
from test_original_pdf import _kept_pdf, _ready
from test_reader_screen import Setup, _lecture, _open, _reader
from test_reader_screen import _theme as _theme

# Focus mode keys: Alt+arrow, and Option+Cmd+arrow on macOS (Option+arrow moves by word).
HOIST_MODS = (
    Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier
    if sys.platform == "darwin"
    else Qt.KeyboardModifier.AltModifier
)

TITLE = "Chapter 4 Memory"
HEADING = "1. Key Characteristics of Computer Memory"
LOCATION = "Location"
CAPACITY = "Capacity"
INTERNAL = "Internal memory is often main memory"
CHAPTER_2 = "Chapter 5 Cache"
MAPPING = "2. Mapping functions"
MINE = "My exam summary"  # a heading the student wrote: no source page
DIRECT = "Direct mapping"
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _note(setup: Setup) -> dict[str, int]:
    """The mockup's lecture, then a second chapter long enough to scroll: a heading with
    a page, a heading the student wrote under it, and a block of lines."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    note = ids["note"]

    def add(kind: NodeType, text: str, parent: str | None, page: int | None) -> None:
        parent_id = ids[parent] if parent else None
        ids[text] = setup.repo.add_node(note, kind, text, parent_id=parent_id, source_page=page).id

    add(NodeType.CHAPTER, CHAPTER_2, None, 7)
    add(NodeType.HEADING, MAPPING, CHAPTER_2, 7)
    add(NodeType.HEADING, MINE, MAPPING, None)
    add(NodeType.BLOCK, DIRECT, MAPPING, 8)
    for n in range(40):
        add(NodeType.LINE, f"Line {n} about direct mapping", DIRECT, 8)
    return ids


def _start(setup: Setup, *, outline: bool = True) -> dict[str, int]:
    ids = _note(setup)
    _open(setup, ids)
    if outline:
        setup.reader.outliner.set_outline_open(True)
    return ids


def _outline(setup: Setup) -> SidebarOutline:
    return setup.reader.outline


def _shape(panel: SidebarOutline) -> list[object]:
    """The tree as shown: (text, [children]) or text for an entry with none."""

    def of(item: object) -> object:
        from PySide6.QtWidgets import QTreeWidgetItem

        assert isinstance(item, QTreeWidgetItem)
        kids = [of(item.child(i)) for i in range(item.childCount())]
        return (item.text(0), kids) if kids else item.text(0)

    tree = panel.tree
    return [of(tree.topLevelItem(i)) for i in range(tree.topLevelItemCount())]


def _click_entry(setup: Setup, node_id: int) -> None:
    """A real click on an outline entry, scrolled into the sidebar's view first."""
    panel = _outline(setup)
    item = panel.item(node_id)
    assert item is not None
    rect = panel.tree.visualItemRect(item)
    viewport = panel.tree.viewport()
    setup.reader.sidebar.list_scroll.ensureVisible(
        *_in_list(setup, viewport.mapTo(panel, rect.center())), 0, 40
    )
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, rect.center())


def _in_list(setup: Setup, point: QPoint) -> tuple[int, int]:
    host = setup.reader.sidebar.list_scroll.widget()
    assert host is not None
    at = _outline(setup).mapTo(host, point)
    return at.x(), at.y()


def _focused_row_id(setup: Setup) -> int | None:
    widget = QApplication.focusWidget()
    view = setup.reader.note_view
    while widget is not None and widget is not view:
        if widget in view.rows():
            return int(widget.node_id)
        widget = widget.parentWidget()
    return None


def _key(widget: object, key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(widget, key, mods)  # type: ignore[call-overload]


def _focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def _row_in_view(setup: Setup, node_id: int) -> bool:
    view = setup.reader.note_view
    row = view.row(node_id)
    assert row is not None
    top = view.verticalScrollBar().value()
    y = view.row_y(row)
    return top <= y < top + view.viewport().height()


# The sidebar's ⋮ menu


def test_outline_in_a_notes_menu_folds_the_tree_out_under_it(setup: Setup) -> None:
    ids = _start(setup, outline=False)
    reader = setup.reader
    assert not _outline(setup).isVisible()
    entry = reader.sidebar.note_entries()[ids["note"]]
    QTest.mouseClick(entry.menu_button, Qt.MouseButton.LeftButton)
    menu = entry.menu
    assert menu is not None
    outline = menu.buttons["outline"]
    assert outline.isCheckable() and not outline.isChecked()
    QTest.mouseClick(outline, Qt.MouseButton.LeftButton)
    assert _outline(setup).isVisible() and reader.outliner.is_outline_open()
    assert reader.note_view.isAncestorOf(_focused())  # the keyboard stays on the note

    # Opened again, the menu (here by a right-click) shows Outline ticked; it hides it.
    local = QPoint(30, entry.height() // 2)
    QApplication.sendEvent(
        entry,
        QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, entry.mapToGlobal(local)),
    )
    menu = entry.menu
    assert menu is not None and menu.buttons["outline"].isChecked()
    QTest.mouseClick(menu.buttons["outline"], Qt.MouseButton.LeftButton)
    assert not _outline(setup).isVisible() and not reader.outliner.is_outline_open()


def test_outline_in_another_notes_menu_opens_that_note_with_its_outline(setup: Setup) -> None:
    ids = _start(setup, outline=False)
    book = setup.repo.list_notebooks()[0]
    other = _lecture(setup.repo, book.id, "Chapter 6 Buses")
    reader = setup.reader
    reader.show_notebook(book.id, ids["note"])
    menu = reader.sidebar.note_entries()[other["note"]].open_menu()
    assert menu is not None and not menu.buttons["outline"].isChecked()
    QTest.mouseClick(menu.buttons["outline"], Qt.MouseButton.LeftButton)
    assert reader.note_id == other["note"]
    assert _outline(setup).isVisible()
    assert _outline(setup).texts() == ["Chapter 6 Buses", HEADING]


def test_the_outline_stays_open_for_the_next_note_and_the_next_run(
    qtbot: QtBot, setup: Setup
) -> None:
    ids = _start(setup)
    other = _reader(qtbot, setup.repo, setup.folder, setup.settings)  # the app opened again
    assert other.show_notebook(setup.repo.list_notebooks()[0].id, ids["note"])
    assert other.outline.isVisible()
    assert other.outline.texts()[0] == TITLE


def test_an_empty_notebook_shows_no_outline(setup: Setup) -> None:
    setup.reader.outliner.set_outline_open(True)
    book = setup.repo.create_notebook("Empty")
    assert setup.reader.show_notebook(book.id)
    assert not _outline(setup).isVisible()


# What it lists


def test_only_chapters_and_headings_show_nested_as_in_the_note(setup: Setup) -> None:
    _start(setup)
    assert _shape(_outline(setup)) == [
        (TITLE, [HEADING]),
        (CHAPTER_2, [(MAPPING, [MINE])]),
    ]
    texts = _outline(setup).texts()
    assert LOCATION not in texts and INTERNAL not in texts and "CS1234:" not in texts


def test_a_note_with_no_sections_says_so(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    note = setup.repo.create_note(book.id, "Loose notes")
    setup.repo.add_node(note.id, NodeType.BLOCK, "Just a block", source_page=None)
    assert setup.reader.show_notebook(book.id, note.id)
    setup.reader.outliner.set_outline_open(True)
    panel = _outline(setup)
    assert panel.empty_label.isVisible() and not panel.tree.isVisible()


def test_the_tree_folds_out_under_the_open_notes_title(setup: Setup) -> None:
    ids = _start(setup)
    book = setup.repo.list_notebooks()[0]
    other = _lecture(setup.repo, book.id, "Chapter 6 Buses")
    reader = setup.reader
    reader.show_notebook(book.id, ids["note"])
    entries = reader.sidebar.note_entries()
    panel = _outline(setup)
    assert panel.isVisible() and panel.parentWidget() is entries[ids["note"]].parentWidget()
    below = entries[ids["note"]].geometry().bottom()
    assert below <= panel.y() < entries[other["note"]].y()  # between the two titles
    assert panel.tree.verticalScrollBar().maximum() == 0  # as tall as its entries
    reader.open_note(other["note"])  # it follows the open note
    assert entries[other["note"]].geometry().bottom() <= panel.y()
    assert panel.texts() == ["Chapter 6 Buses", HEADING]


def test_dragging_notes_still_lands_between_titles_with_the_outline_open(setup: Setup) -> None:
    ids = _start(setup)
    book = setup.repo.list_notebooks()[0]
    other = _lecture(setup.repo, book.id, "Chapter 6 Buses")
    sidebar = setup.reader.sidebar
    setup.reader.show_notebook(book.id, ids["note"])
    panel = _outline(setup)
    # A drop over the open note's outline goes before the next note, not inside it.
    assert sidebar.drop_slot(panel.y() + 4) in (0, 1)
    assert sidebar.drop_slot(sidebar.note_entries()[other["note"]].geometry().bottom()) == 2


def test_the_outline_key_opens_a_collapsed_sidebar(setup: Setup) -> None:
    ids = _start(setup, outline=False)
    reader = setup.reader
    reader.sidebar.set_open(False, notify=True)
    view = reader.note_view
    view.setFocus()
    _key(view, Qt.Key.Key_O, CTRL | SHIFT)
    assert reader.sidebar.is_open and _outline(setup).isVisible()
    assert _outline(setup).tree.hasFocus()
    _key(_outline(setup).tree, Qt.Key.Key_Return)
    assert _focused_row_id(setup) == ids[TITLE]


def test_a_collapsed_sidebar_keeps_the_outline_up_to_date(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.sidebar.set_open(False, notify=True)
    assert not _outline(setup).isVisible()
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None and editor.set_type([ids[LOCATION]], NodeType.HEADING)
    reader.sidebar.set_open(True, notify=True)
    assert LOCATION in _outline(setup).texts()


# Clicking: scroll to the entry


def test_clicking_an_entry_scrolls_to_it_and_focuses_its_row(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.note_view.collapse(ids[MAPPING])  # the student's heading is hidden under it
    assert reader.note_view.is_hidden(ids[MINE])
    _click_entry(setup, ids[MINE])
    assert not reader.note_view.is_hidden(ids[MINE])  # opened to show it
    assert _row_in_view(setup, ids[MINE])
    assert _focused_row_id(setup) == ids[MINE]
    _click_entry(setup, ids[TITLE])  # and back up
    assert _row_in_view(setup, ids[TITLE]) and _focused_row_id(setup) == ids[TITLE]


def test_clicking_an_entry_outside_the_hoisted_branch_shows_the_whole_note(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.focus_mode.hoist(ids[MAPPING])
    _click_entry(setup, ids[HEADING])
    assert reader.note_view.hoist is None
    assert _focused_row_id(setup) == ids[HEADING]
    assert reader.focus_mode.hoist(ids[MAPPING])
    _click_entry(setup, ids[MINE])  # inside the branch: the hoist stays
    assert reader.note_view.hoist == ids[MAPPING]
    assert _focused_row_id(setup) == ids[MINE]


def test_clicking_a_chevron_folds_the_entry_without_jumping(setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    item = panel.item(ids[CHAPTER_2])
    assert item is not None and item.isExpanded()
    rect = panel.tree.visualItemRect(item)
    chevron = QPoint(rect.left() - panel.tree.indentation() // 2, rect.center().y())
    top = setup.reader.note_view.verticalScrollBar().value()
    QTest.mouseClick(panel.tree.viewport(), Qt.MouseButton.LeftButton, NONE, chevron)
    assert not item.isExpanded()
    assert setup.reader.note_view.verticalScrollBar().value() == top


# Focus on section (hoist)


def test_alt_right_in_the_outline_puts_focus_mode_on_the_entry(setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    panel.focus_list()
    panel.set_current(ids[MAPPING])
    _key(panel.tree, Qt.Key.Key_Right, HOIST_MODS)
    assert setup.reader.note_view.hoist == ids[MAPPING]
    assert setup.reader.hoist_bar.isVisible()
    assert _focused_row_id(setup) == ids[MAPPING]  # the keyboard carries on in the section


def test_the_outline_and_the_row_menu_use_the_same_words() -> None:
    assert FOCUS_TEXT == FOCUS_ON_TEXT == "Focus on section"


def test_an_entrys_menu_holds_focus_on_section_alone(setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    item = panel.item(ids[HEADING])
    assert item is not None
    local = panel.tree.visualItemRect(item).center()
    QApplication.sendEvent(
        panel.tree.viewport(),
        QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, local, panel.tree.viewport().mapToGlobal(local)
        ),
    )
    menu = panel.menu
    assert menu is not None
    (focus,) = menu.actions()  # going there is a plain click: the menu only focuses
    assert focus.text() == FOCUS_TEXT
    menu.close()
    focus.trigger()
    assert setup.reader.note_view.hoist == ids[HEADING]
    assert _focused_row_id(setup) == ids[HEADING]


def test_an_entrys_menu_is_deleted_once_closed(setup: Setup) -> None:
    """One menu is made for every opening: they must not pile up (task 7.1)."""
    ids = _start(setup)
    panel = _outline(setup)
    item = panel.item(ids[HEADING])
    assert item is not None
    viewport = panel.tree.viewport()
    local = panel.tree.visualItemRect(item).center()
    for _ in range(3):
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, local, viewport.mapToGlobal(local)
        )
        QApplication.sendEvent(viewport, event)
        menu = panel.menu
        assert menu is not None and menu.isVisible()
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        assert panel.menu is None
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert panel.findChildren(QMenu) == []


def test_focus_on_section_waits_while_a_version_is_on_show(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode() and reader.note_list.rename_note("Chapter 4: Memory")
    assert reader.save_edits()  # one version
    (version, *_) = setup.repo.list_versions(ids["note"])
    assert reader.versions.view_version(version.id)
    panel = _outline(setup)
    menu = panel.open_menu(ids[HEADING], QPoint(0, 0))
    (focus,) = menu.actions()
    assert not focus.isEnabled()
    menu.close()
    assert not reader.outliner.focus_on_section(ids[HEADING])
    reader.versions.view_current()
    assert panel.focus_allowed


# Following edits


def test_typing_in_a_heading_shows_in_the_outline(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    assert reader.note_view.edit(ids[MAPPING], len(MAPPING))
    box = reader.note_view.editor
    assert box is not None
    QTest.keyClicks(box, " and caches")
    assert MAPPING + " and caches" in _outline(setup).texts()
    assert box.hasFocus()  # the outline never takes the keyboard from the text


def test_new_moved_and_undone_headings_show_in_the_outline(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    assert editor.set_type([ids[LOCATION]], NodeType.HEADING)  # a block becomes a heading
    assert _shape(_outline(setup))[0] == (TITLE, [(HEADING, [LOCATION])])
    assert editor.outdent([ids[LOCATION]])  # moved up a level: beside the old heading
    assert _shape(_outline(setup))[0] == (TITLE, [HEADING, LOCATION])
    reader.editing.undo()
    reader.editing.undo()
    assert _shape(_outline(setup))[0] == (TITLE, [HEADING])
    assert editor.drop_blocks([ids[MINE]])
    assert MINE not in _outline(setup).texts()
    reader.editing.undo()
    assert MINE in _outline(setup).texts()


# The section in view


def test_the_section_at_the_top_of_the_page_is_highlighted(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    view = setup.reader.note_view
    view.scroll_to(ids["Line 20 about direct mapping"])
    qtbot.waitUntil(lambda: panel.in_view == ids[MINE])  # the last section before it
    item = panel.item(ids[MINE])
    assert item is not None
    assert item.foreground(0).color() == QColor(DARK.accent)
    view.scroll_to_top()
    qtbot.waitUntil(lambda: panel.in_view == ids[TITLE])
    assert item.data(0, Qt.ItemDataRole.ForegroundRole) is None


# The keyboard


def test_the_outline_is_fully_usable_from_the_keyboard(setup: Setup) -> None:
    ids = _start(setup, outline=False)
    reader = setup.reader
    panel = _outline(setup)
    view = reader.note_view
    view.setFocus()
    _key(view, Qt.Key.Key_O, CTRL | SHIFT)  # opens it, the keyboard in it
    assert panel.isVisible() and panel.tree.hasFocus()
    assert panel.current_id() == ids[TITLE]
    tree = panel.tree
    _key(tree, Qt.Key.Key_Down)
    assert panel.current_id() == ids[HEADING]
    _key(tree, Qt.Key.Key_Down)
    assert panel.current_id() == ids[CHAPTER_2]
    _key(tree, Qt.Key.Key_Left)  # collapses
    assert not panel.is_expanded(ids[CHAPTER_2])
    _key(tree, Qt.Key.Key_Right)  # expands
    assert panel.is_expanded(ids[CHAPTER_2])
    _key(tree, Qt.Key.Key_Right)  # into its first section
    assert panel.current_id() == ids[MAPPING]
    assert tree.hasFocus()  # moving never jumps
    _key(tree, Qt.Key.Key_Return)  # Enter jumps: the keyboard goes to the row
    assert _focused_row_id(setup) == ids[MAPPING]

    _key(_focused(), Qt.Key.Key_O, CTRL | SHIFT)  # back into the outline, where it was
    assert tree.hasFocus() and panel.current_id() == ids[MAPPING]
    _key(tree, Qt.Key.Key_Escape)  # Escape: back to the note, the outline stays
    assert _focused_row_id(setup) == ids[MAPPING] and panel.isVisible()

    _key(_focused(), Qt.Key.Key_O, CTRL | SHIFT)
    _key(tree, Qt.Key.Key_O, CTRL | SHIFT)  # in it: closes it, the keyboard to the note
    assert not panel.isVisible()
    assert _focused_row_id(setup) == ids[MAPPING]


def test_the_menu_key_opens_an_entrys_menu(setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    panel.focus_list()
    panel.set_current(ids[MAPPING])
    local = QPoint(4, 4)
    QApplication.sendEvent(
        panel.tree,
        QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, local, panel.tree.mapToGlobal(local)),
    )
    assert panel.menu is not None
    panel.menu.close()


def test_tab_goes_from_the_notes_title_into_its_outline_then_on(setup: Setup) -> None:
    if QGuiApplication.styleHints().tabFocusBehavior() != Qt.TabFocusBehavior.TabFocusAllControls:
        # macOS: Tab reaches buttons only with Keyboard navigation on in System Settings.
        pytest.skip("Tab skips buttons on this system (macOS Keyboard navigation is off)")
    ids = _start(setup)
    book = setup.repo.list_notebooks()[0]
    other = _lecture(setup.repo, book.id, "Chapter 6 Buses")
    reader = setup.reader
    reader.show_notebook(book.id, ids["note"])
    entries = reader.sidebar.note_entries()
    entries[ids["note"]].setFocus()
    _key(entries[ids["note"]], Qt.Key.Key_Tab)  # its ⋮ button
    assert entries[ids["note"]].menu_button.hasFocus()
    _key(_focused(), Qt.Key.Key_Tab)
    assert _outline(setup).tree.hasFocus()
    _key(_focused(), Qt.Key.Key_Tab)
    assert entries[other["note"]].hasFocus()


def test_the_outline_key_clashes_with_no_other_key() -> None:
    assert shortcuts.shortcut("outline").keys == OUTLINE_KEYS  # in the table (6.15)
    taken = {
        QKeySequence(key).toString()
        for shortcut in shortcuts.SHORTCUTS
        if shortcut.name != "outline"
        for key in shortcut.keys
    }
    for key in OUTLINE_KEYS:
        assert QKeySequence(key).toString() not in taken


# PDF only and Split


def test_in_pdf_only_an_entry_with_a_page_turns_the_pdf(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    _kept_pdf(setup, ids["note"])
    reader.reload_note()
    _ready(qtbot, reader)
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    _click_entry(setup, ids[MAPPING])  # from page 7
    assert reader.pdf.effective_pdf_mode() is PdfMode.PDF  # the note stays hidden
    qtbot.waitUntil(lambda: reader.pdf_pane.page == 7)
    assert _outline(setup).in_view == ids[MAPPING]


def test_in_pdf_only_an_entry_with_no_page_shows_the_note(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    _kept_pdf(setup, ids["note"])
    reader.reload_note()
    _ready(qtbot, reader)
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    _click_entry(setup, ids[MINE])  # written by the student
    assert reader.pdf.effective_pdf_mode() is PdfMode.SPLIT
    assert reader.pdf.note_shown() and _focused_row_id(setup) == ids[MINE]


def test_the_outline_shows_in_split(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.setMinimumWidth(1500)  # room for the sidebar, also on a smaller screen
    _kept_pdf(setup, ids["note"])
    reader.reload_note()
    _ready(qtbot, reader)
    assert reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert _outline(setup).isVisible()
    _click_entry(setup, ids[MINE])
    assert _focused_row_id(setup) == ids[MINE]


# The look


def test_connector_lines_are_drawn_crisp_in_the_border_colour(setup: Setup) -> None:
    ids = _start(setup)
    panel = _outline(setup)
    tree = panel.tree
    item = panel.item(ids[MINE])  # third level: lines from both levels above
    assert item is not None
    image = tree.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    rect = tree.visualItemRect(item)
    border = QColor(DARK.border).rgb()
    stub_y = int(rect.center().y() * ratio)
    # The stub to the entry runs left from the text, in the border colour exactly.
    xs = range(int((rect.left() - tree.indentation()) * ratio), int(rect.left() * ratio))
    assert any(image.pixel(x, stub_y) == border for x in xs)
