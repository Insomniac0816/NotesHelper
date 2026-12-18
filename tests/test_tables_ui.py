"""Tables in the reader (task 6.9), with real keys and clicks.

Inserting with Ctrl/Cmd+Shift+T or Insert > Table, typing in cells, Tab and Shift+Tab
between them (Tab past the last cell adds a row), Enter down a column, the row menu's row
and column actions as one undo step each, and where the focus ends up after each; then
Save, so the table is in the database and its cells are searchable.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QTextEdit, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.cell_editor import CellEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

LINE = "Internal memory is often main memory"
AFTER = "Registers are local memory"  # LINE's child: shown right below it
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _edit(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClick(widget, key, mods)


def _type(text: str) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClicks(widget, text)


def _cell(setup: Setup) -> tuple[int, tuple[int, int]]:
    """The table and cell the keyboard focus is typing in."""
    view = setup.reader.note_view
    focused = QApplication.focusWidget()
    assert isinstance(focused, CellEditor), focused
    assert focused is view.editor and focused.isVisible()
    row = view.editing_row
    assert isinstance(row, TableRow)
    assert row.cell == focused.cell
    assert focused.node_id == row.node_id
    return row.node_id, focused.cell


def _table(editor: NoteEditor, node_id: int) -> Table:
    return Table.from_json(editor.tree[node_id].content)


def _insert_table(setup: Setup, ids: dict[str, int]) -> int:
    """Click LINE's text, Escape, then Ctrl+Shift+T. Returns the new table's id."""
    view = setup.reader.note_view
    row = view.row(ids[LINE])
    assert row is not None
    rect = row.outline_rect()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, rect.center().toPoint())
    _press(Qt.Key.Key_Escape)
    _press(Qt.Key.Key_T, CTRL | SHIFT)
    node_id, cell = _cell(setup)
    assert cell == (0, 0)
    return node_id


def _menu_action(name: str, open_menu: Callable[[], None]) -> None:
    """Open the row menu and trigger its action ``name`` with the keyboard's Enter."""
    done: list[str] = []

    def pick(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: pick(tries - 1))
            return
        action = next(a for a in popup.actions() if a.objectName() == name)
        assert action.isEnabled()
        popup.setActiveAction(action)
        QTest.keyClick(popup, Qt.Key.Key_Return)
        done.append(name)

    QTimer.singleShot(0, pick)
    open_menu()
    assert done == [name]


def test_ctrl_shift_t_inserts_a_table_after_the_row_and_types_in_its_cells(
    setup: Setup,
) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    node = editor.tree[table_id]
    assert node.type is NodeType.TABLE
    assert node.parent_id == editor.tree[ids[LINE]].parent_id
    assert node.position == editor.tree[ids[LINE]].position + 1
    _type("Enzyme")
    _press(Qt.Key.Key_Tab)
    assert _cell(setup) == (table_id, (0, 1))
    _type("Optimum")
    _press(Qt.Key.Key_Tab)
    _press(Qt.Key.Key_Tab)
    assert _cell(setup) == (table_id, (1, 0))  # Tab wraps to the next row
    _type("Pepsin")
    _press(Qt.Key.Key_Backtab, SHIFT)
    assert _cell(setup) == (table_id, (0, 2))
    table = _table(editor, table_id)
    assert table.rows[0] == ("Enzyme", "Optimum", "") and table.cell(1, 0) == "Pepsin"
    assert table.header


def test_insert_dropdown_offers_a_table(setup: Setup) -> None:
    ids, editor = _edit(setup)
    view = setup.reader.note_view
    row = view.row(ids[LINE])
    assert row is not None
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, row.outline_rect().center().toPoint())
    _press(Qt.Key.Key_Escape)
    before = len(editor.tree)
    setup.reader.toolbar.insert_chosen.emit(NodeType.TABLE)
    assert len(editor.tree) == before + 1
    table_id, cell = _cell(setup)
    assert editor.tree[table_id].type is NodeType.TABLE and cell == (0, 0)


def test_enter_goes_down_and_never_breaks_a_cell(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _press(Qt.Key.Key_Tab)
    _type("a")
    _press(Qt.Key.Key_Return, SHIFT)  # no line break in a cell
    _press(Qt.Key.Key_Return)
    assert _cell(setup) == (table_id, (1, 1))
    _press(Qt.Key.Key_Down)
    assert _cell(setup) == (table_id, (2, 1))
    _press(Qt.Key.Key_Up)
    assert _cell(setup) == (table_id, (1, 1))
    assert _table(editor, table_id).cell(0, 1) == "a"


def test_tab_in_the_last_cell_adds_a_row_as_one_undo_step(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    view = setup.reader.note_view
    assert view.edit_cell(table_id, 2, 2)
    _press(Qt.Key.Key_Tab)
    assert _table(editor, table_id).row_count == 4
    assert _cell(setup) == (table_id, (3, 0))
    assert editor.session.history.undo_label == "Insert row"
    _press(Qt.Key.Key_Z, CTRL)
    assert _table(editor, table_id).row_count == 3
    focused_table, _ = _cell(setup)  # the focus stays in the table
    assert focused_table == table_id


def test_typing_is_undone_and_redone_in_the_cell(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _press(Qt.Key.Key_Tab)
    _type("pH")
    _press(Qt.Key.Key_Z, CTRL)
    assert _table(editor, table_id).cell(0, 1) == ""
    assert _cell(setup) == (table_id, (0, 1))
    _press(Qt.Key.Key_Z, CTRL | SHIFT)
    assert _table(editor, table_id).cell(0, 1) == "pH"
    assert _cell(setup) == (table_id, (0, 1))


@pytest.mark.parametrize(
    ("action", "shape", "cell"),
    [
        ("rowAbove", (4, 3), (1, 1)),
        ("rowBelow", (4, 3), (2, 1)),
        ("deleteRow", (2, 3), (1, 0)),
        ("columnLeft", (3, 4), (1, 1)),
        ("columnRight", (3, 4), (1, 2)),
        ("deleteColumn", (3, 2), (1, 1)),
    ],
)
def test_the_row_menu_changes_rows_and_columns_keeping_the_focus_in_a_cell(
    setup: Setup, action: str, shape: tuple[int, int], cell: tuple[int, int]
) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    view = setup.reader.note_view
    assert view.edit_cell(table_id, 1, 1)
    _menu_action(action, lambda: _press(Qt.Key.Key_F10, CTRL | SHIFT))
    table = _table(editor, table_id)
    assert (table.row_count, table.column_count) == shape
    assert _cell(setup) == (table_id, cell)
    _press(Qt.Key.Key_Z, CTRL)  # one undo step
    table = _table(editor, table_id)
    assert (table.row_count, table.column_count) == (3, 3)


def test_the_header_row_turns_off_and_on(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _menu_action("headerRow", lambda: _press(Qt.Key.Key_F10, CTRL | SHIFT))
    assert not _table(editor, table_id).header
    assert _cell(setup) == (table_id, (0, 0))
    _menu_action("headerRow", lambda: _press(Qt.Key.Key_F10, CTRL | SHIFT))
    assert _table(editor, table_id).header


def test_clicking_a_cell_edits_that_cell(setup: Setup) -> None:
    ids, _ = _edit(setup)
    table_id = _insert_table(setup, ids)
    _press(Qt.Key.Key_Escape)
    view = setup.reader.note_view
    row = view.row(table_id)
    assert isinstance(row, TableRow)
    point = row.cell_rect(2, 1).center().toPoint()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, point)
    assert _cell(setup) == (table_id, (2, 1))


def _editor_in_view(setup: Setup) -> bool:
    view = setup.reader.note_view
    editor = view.editor
    assert editor is not None
    top = editor.mapTo(view.viewport(), QPoint(0, 0)).y()
    return top >= 0 and top + editor.height() <= view.viewport().height()


def test_a_table_taller_than_the_view_scrolls_to_the_cell_not_its_top(setup: Setup) -> None:
    """Opening a cell scrolls only as far as that cell: it used to jump to the table's
    top whenever the table did not fit in view."""
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    view = setup.reader.note_view
    while _table(editor, table_id).row_count < 40:  # Tab in the last cell adds a row
        assert view.edit_cell(table_id, _table(editor, table_id).row_count - 1, 2)
        _press(Qt.Key.Key_Tab)
        assert _editor_in_view(setup)
    row = view.row(table_id)
    assert isinstance(row, TableRow)
    bar = view.verticalScrollBar()
    assert row.height() > view.viewport().height()
    assert view.row_y(row) < bar.value()  # the table's top is out of view
    for _ in range(5):  # Up moves cell by cell; the view follows without jumping
        _press(Qt.Key.Key_Up)
        assert _editor_in_view(setup)
    _press(Qt.Key.Key_Escape)
    # Clicking a cell already in view leaves the scroll where it is.
    before = bar.value()
    middle = view.viewport().height() // 2
    point = row.mapFrom(view.viewport(), QPoint(0, middle))
    r, _ = row.cell_at(point.toPointF())
    target = row.cell_rect(r, 1).center().toPoint()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, target)
    assert _cell(setup) == (table_id, (r, 1))
    assert bar.value() == before
    assert _editor_in_view(setup)


def test_up_from_the_first_row_leaves_the_table(setup: Setup) -> None:
    ids, _ = _edit(setup)
    _insert_table(setup, ids)
    _press(Qt.Key.Key_Up)
    view = setup.reader.note_view
    focused = QApplication.focusWidget()
    assert not isinstance(focused, CellEditor) and focused is view.editor
    assert view.editing_row is not None
    # Above the table: LINE's last descendant shown.
    assert view.editing_row.node_id in {ids[LINE], ids[AFTER]}


def test_a_saved_table_is_stored_and_searchable(setup: Setup) -> None:
    ids, _ = _edit(setup)
    table_id = _insert_table(setup, ids)
    _type("Kinase")
    assert setup.reader.save_edits()
    stored = [n for n in setup.repo.search("kinase") if n.type is NodeType.TABLE]
    assert len(stored) == 1 and table_id < 0 < stored[0].id
    assert Table.from_json(stored[0].content).cell(0, 0) == "Kinase"
    assert setup.repo.search("header") == []


def test_reading_mode_shows_the_table_and_search_lights_its_cell(setup: Setup) -> None:
    ids, _ = _edit(setup)
    _insert_table(setup, ids)
    _press(Qt.Key.Key_Tab)
    _type("Trypsin")
    assert setup.reader.save_edits()
    view = setup.reader.note_view
    rows = [r for r in view.rows() if isinstance(r, TableRow)]
    assert len(rows) == 1 and not rows[0].editing
    reader = setup.reader
    reader.search.setText("trypsin")
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    table = rows[0].table
    assert rows[0].highlights == [(table.offset_of(0, 1), len("Trypsin"))]
    span = rows[0].span_rect(*rows[0].highlights[0])
    assert rows[0].cell_rect(0, 1).contains(span.center())


# Right-click: the clicked cell is the one the menu acts on


def _fill(setup: Setup, table_id: int) -> None:
    """Cells named by their place: "r0c0", "r0c1", ..."""
    view = setup.reader.note_view
    for r in range(3):
        for c in range(3):
            assert view.edit_cell(table_id, r, c)
            _type(f"r{r}c{c}")


def _right_click(widget: QWidget, point: QPoint) -> None:
    reason = QContextMenuEvent.Reason.Mouse
    QApplication.sendEvent(widget, QContextMenuEvent(reason, point, widget.mapToGlobal(point)))


def _table_row(setup: Setup, table_id: int) -> TableRow:
    row = setup.reader.note_view.row(table_id)
    assert isinstance(row, TableRow)
    return row


def test_right_click_on_another_cell_while_typing_acts_on_that_cell(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _fill(setup, table_id)
    assert setup.reader.note_view.edit_cell(table_id, 0, 0)
    row = _table_row(setup, table_id)
    point = row.cell_rect(2, 1).center().toPoint()
    _menu_action("deleteRow", lambda: _right_click(row, point))
    table = _table(editor, table_id)
    assert [r[0] for r in table.rows] == ["r0c0", "r1c0"]  # row 2 went, not row 0
    assert _cell(setup) == (table_id, (1, 0))  # the nearest row left


def test_right_click_on_a_cell_when_not_typing_acts_on_that_cell(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _fill(setup, table_id)
    _press(Qt.Key.Key_Escape)
    assert not isinstance(QApplication.focusWidget(), CellEditor)
    row = _table_row(setup, table_id)
    point = row.cell_rect(1, 0).center().toPoint()
    _menu_action("deleteColumn", lambda: _right_click(row, point))
    assert _table(editor, table_id).rows[0] == ("r0c1", "r0c2")
    assert _cell(setup) == (table_id, (1, 0))


def _menu_names(open_menu: Callable[[], object]) -> list[str]:
    """Open a menu and read its actions (object name, else text), then Escape."""
    seen: list[str] = []

    def read(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: read(tries - 1))
            return
        seen.extend(a.objectName() or a.text() for a in popup.actions() if not a.isSeparator())
        QTest.keyClick(popup, Qt.Key.Key_Escape)

    QTimer.singleShot(0, read)
    open_menu()
    return seen


@pytest.mark.parametrize("reason", ["mouse", "keyboard"])
def test_the_cell_editor_menu_holds_text_and_table_actions(setup: Setup, reason: str) -> None:
    ids, _ = _edit(setup)
    table_id = _insert_table(setup, ids)
    _type("pH")
    typing = QApplication.focusWidget()
    assert isinstance(typing, CellEditor)
    point = typing.cursorRect().center()
    kind = (
        QContextMenuEvent.Reason.Mouse if reason == "mouse" else QContextMenuEvent.Reason.Keyboard
    )
    # A mouse right-click reaches a text box through its viewport, the Menu key the box.
    target = typing.viewport() if reason == "mouse" else typing
    names = _menu_names(
        lambda: QApplication.sendEvent(
            target, QContextMenuEvent(kind, point, target.mapToGlobal(point))
        )
    )
    assert any("paste" in n.lower() for n in names) and any("copy" in n.lower() for n in names)
    assert {"rowAbove", "deleteRow", "deleteColumn", "headerRow"} <= set(names)
    assert names.index("deleteRow") > max(i for i, n in enumerate(names) if "paste" in n.lower())
    assert _cell(setup) == (table_id, (0, 0)) and typing.hasFocus()  # still typing there


def _menu_background(open_menu: Callable[[], object]) -> str:
    """Open a menu with ``open_menu`` and return the colour its window is filled with."""
    seen: list[str] = []

    def read(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: read(tries - 1))
            return
        seen.append(popup.palette().window().color().name(QColor.NameFormat.HexArgb))
        QTest.keyClick(popup, Qt.Key.Key_Escape)

    QTimer.singleShot(0, read)
    open_menu()
    assert len(seen) == 1
    return seen[0]


def test_the_cell_editor_menu_is_drawn_on_the_menu_surface(setup: Setup) -> None:
    """A right-click while typing in a cell: the menu is a child of the text box, whose
    see-through rule once reached it too and drew it black."""
    ids, _ = _edit(setup)
    _insert_table(setup, ids)
    typing = QApplication.focusWidget()
    assert isinstance(typing, CellEditor)
    point = typing.cursorRect().center()
    target = typing.viewport()
    reason = QContextMenuEvent.Reason.Mouse
    background = _menu_background(
        lambda: QApplication.sendEvent(
            target, QContextMenuEvent(reason, point, target.mapToGlobal(point))
        )
    )
    assert background == QColor(DARK.surface).name(QColor.NameFormat.HexArgb)
    assert typing.viewport().palette().window().color().alpha() == 0  # still see-through


@pytest.mark.parametrize("name", ["inlineEditor", "sidebarRename"])
def test_text_box_menus_are_not_see_through(qtbot: QtBot, name: str) -> None:
    """The see-through rules of the note's and the sidebar's text boxes are for their
    viewport only, not for the menu a right-click opens on them."""
    box = QTextEdit()
    box.setObjectName(name)
    qtbot.addWidget(box)
    box.show()
    menu = box.createStandardContextMenu()
    menu.ensurePolished()
    assert menu.palette().window().color().name() == DARK.surface
    assert box.viewport().palette().window().color().alpha() == 0
    menu.deleteLater()


def test_the_cell_editor_menu_acts_on_its_cell(setup: Setup) -> None:
    ids, editor = _edit(setup)
    table_id = _insert_table(setup, ids)
    _fill(setup, table_id)
    assert setup.reader.note_view.edit_cell(table_id, 1, 2)
    typing = QApplication.focusWidget()
    assert isinstance(typing, CellEditor)
    point = typing.cursorRect().center()
    _menu_action("deleteColumn", lambda: _right_click(typing.viewport(), point))
    assert _table(editor, table_id).rows[1] == ("r1c0", "r1c1")
    assert _cell(setup) == (table_id, (1, 1))
