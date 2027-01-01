"""Large, narrow and sized tables in the reader (task 8.12), with real keys and mouse.

A key in a 50 by 8 table lays out one cell; a table too wide for its room scrolls sideways
inside its row and follows the cell being typed in; column borders are dragged or
double-clicked; Shift+Enter starts a new line in a cell. The focus is checked after each.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable

import pytest
from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import READER_WIDTH, ReaderWidth
from notes_helper.core.table import MIN_WIDTH, SHARED_MIN_WIDTH, Table
from notes_helper.ui.editor.cell_editor import CellEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.table_row import TableRow
from screen_fit import needs_window
from test_original_pdf import _kept_pdf
from test_reader_screen import Setup, _lecture, _open
from test_tables_ui import _cell, _press, _table, _table_row, _type
from test_tables_ui import _theme as _theme
from test_tables_ui import setup as setup

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
KEY_LIMIT_MS = 60.0  # about 9 on the machine of docs/performance.md, 77 before 8.12
SCROLL_LIMIT_MS = 40.0  # about 2 there, 52 before


def _big(rows: int, columns: int) -> Table:
    return Table(
        tuple(
            tuple(f"r{r}c{c}" + " word" * ((r + c) % 6) for c in range(columns))
            for r in range(rows)
        )
    )


def _show(
    setup: Setup, table: Table, *, width: int = 1500, edit: bool = True, split: bool = False
) -> int:
    """The mockup's lecture with ``table`` at its end, in edit mode, and in Split with a PDF
    if ``split``. Returns its id."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    node = setup.repo.add_node(ids["note"], NodeType.TABLE, table.to_json())
    setup.reader.resize(width, 800)
    if split:
        _kept_pdf(setup, ids["note"])
    _open(setup, ids)
    if split:
        assert setup.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    if edit:
        assert setup.reader.enter_edit_mode()
    view = setup.reader.note_view
    view.ensureVisible(0, view.row_y(_table_row(setup, node.id)) + 40)
    QApplication.processEvents()
    return node.id


def _editor(setup: Setup) -> NoteEditor:
    editor = setup.reader.editor
    assert editor is not None
    return editor


def _cell_editor(setup: Setup) -> CellEditor:
    editor = setup.reader.note_view.editor
    assert isinstance(editor, CellEditor)
    return editor


def _border(row: TableRow, column: int, table_row: int = 0) -> QPoint:
    return QPointF(
        row.cell_rect(table_row, column).right(), row.cell_rect(table_row, column).center().y()
    ).toPoint()


class _RestingPointer(QObject):
    """Drops the moves the system reports for the real pointer. It stays where a drag began,
    and one that came late, after the drag's last move, put the border back there."""

    def __init__(self, at: QPoint) -> None:
        super().__init__()
        self._at = at

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        return (
            isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseMove
            and event.globalPosition().toPoint() == self._at
        )


def _drag(row: QWidget, start: QPoint, dx: int) -> None:
    QTest.mouseMove(row, start)
    QTest.mousePress(row, LEFT, NONE, start)
    resting = _RestingPointer(row.mapToGlobal(start))
    row.installEventFilter(resting)
    for step in (dx // 2, dx):
        QTest.mouseMove(row, start + QPoint(step, 0))
        QApplication.processEvents()
    QTest.mouseRelease(row, LEFT, NONE, start + QPoint(dx, 0))
    row.removeEventFilter(resting)
    QApplication.processEvents()


def _wheel(widget: QWidget, dx: int, dy: int, mods: Qt.KeyboardModifier = NONE) -> None:
    """Turn the wheel over ``widget``, as real input: it goes on to its parents if ignored."""
    window = widget.window()
    at = QPointF(widget.mapTo(window, widget.visibleRegion().boundingRect().center()))
    QTest.wheelEvent(window.windowHandle(), at, QPoint(dx, dy), QPoint(), mods)
    QApplication.processEvents()


def _in_view(view: NoteView, row: TableRow, column: int) -> bool:
    cell, seen = row.cell_rect(0, column), row.view_rect()
    return cell.left() >= seen.left() - 1 and cell.right() <= seen.right() + 1


# Speed


def test_a_large_table_lays_out_only_the_cell_that_changed(
    setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    table_id = _show(setup, _big(50, 8))
    row = _table_row(setup, table_id)
    view = setup.reader.note_view
    assert view.edit_cell(table_id, 20, 3)
    QApplication.processEvents()
    laid_out: list[str] = []
    real = TableRow._layout_cell

    def counted(text: str, *args: object) -> object:
        laid_out.append(text)
        return real(text, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(TableRow, "_layout_cell", staticmethod(counted))
    start = _big(50, 8).cell(20, 3)
    times = []
    for n, key in enumerate("abcdefghij", 1):
        laid_out.clear()
        began = time.perf_counter()
        _type(key)
        QApplication.processEvents()
        times.append((time.perf_counter() - began) * 1000)
        assert laid_out == [start + "abcdefghij"[:n]]
    assert statistics.median(times) < KEY_LIMIT_MS, times

    laid_out.clear()
    times.clear()
    for _ in range(10):
        began = time.perf_counter()
        _press(Qt.Key.Key_Tab)
        QApplication.processEvents()
        times.append((time.perf_counter() - began) * 1000)
    assert laid_out == []
    assert _cell(setup) == (table_id, (21, 5))
    assert statistics.median(times) < KEY_LIMIT_MS, times

    assert _editor(setup).insert_table_row(table_id, 5, (5, 0))
    QApplication.processEvents()
    assert set(laid_out) <= {""}  # every other row only moved down

    bar = view.verticalScrollBar()
    top = view.row_y(row)
    times.clear()
    for y in range(top, top + row.height() - 800, 200):
        bar.setValue(y)
        began = time.perf_counter()
        view.viewport().repaint()
        times.append((time.perf_counter() - began) * 1000)
    assert len(times) > 10
    assert statistics.median(times) < SCROLL_LIMIT_MS, times


# Narrow widths


def test_a_table_that_fits_does_not_scroll(setup: Setup) -> None:
    setup.reader.prefs.set(READER_WIDTH, ReaderWidth.WIDE)
    row = _table_row(setup, _show(setup, _big(4, 8)))
    assert row.bar_rect().isNull()
    assert not row.scroll_to_x(100) and row.scroll_x == 0
    widths = {round(row.cell_rect(0, c).width()) for c in range(8)}
    assert len(widths) == 1 and row.cell_rect(0, 7).right() == pytest.approx(
        row.view_rect().right()
    )


@pytest.mark.parametrize("split", [False, True])
def test_a_wide_table_keeps_readable_columns_and_follows_the_cell(
    setup: Setup, split: bool
) -> None:
    table_id = _show(setup, _big(4, 8), width=1500 if split else 1000, split=split)
    view = setup.reader.note_view
    row = _table_row(setup, table_id)
    assert row.view_rect().width() < 8 * SHARED_MIN_WIDTH * 16  # too narrow for eight
    for c in range(8):
        assert row.cell_rect(0, c).width() == pytest.approx(SHARED_MIN_WIDTH * 16)
    assert row.bar_rect().bottom() <= row.height()
    assert not _in_view(view, row, 7)

    assert view.edit_cell(table_id, 0, 0)
    for column in range(1, 8):  # Tab along the row: each cell comes into view
        _press(Qt.Key.Key_Tab)
        assert _cell(setup) == (table_id, (0, column))
        assert _in_view(view, row, column)
        editor = _cell_editor(setup)
        assert editor.mask().isEmpty()  # all of it shows
        assert editor.x() == round(row.cell_text_rect(0, column).x())
    assert row.scroll_x > 0
    _press(Qt.Key.Key_Tab)  # and back to the first column
    assert _cell(setup) == (table_id, (1, 0)) and row.scroll_x == 0


def test_shift_wheel_scrolls_the_table_and_typing_brings_the_cell_back(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 8), width=1000)
    view = setup.reader.note_view
    row = _table_row(setup, table_id)
    assert view.edit_cell(table_id, 1, 0)
    editor = _cell_editor(setup)
    page = view.verticalScrollBar().value()
    _wheel(editor.viewport(), 0, -120, SHIFT)  # over the cell being typed in too
    assert row.scroll_x == 60 and editor.x() == round(row.cell_text_rect(1, 0).x())
    assert not editor.mask().isEmpty()  # cut off where the table is
    for _ in range(9):
        _wheel(row, -120, 0)  # a wheel or trackpad that goes sideways itself
    assert row.scroll_x == pytest.approx(
        row.cell_rect(0, 7).right() - row.view_rect().right() + row.scroll_x
    )
    assert view.verticalScrollBar().value() == page
    assert _cell(setup) == (table_id, (1, 0)) and editor.isVisible()  # still typing there
    _type("x")
    assert row.scroll_x == 0 and editor.mask().isEmpty()
    assert _cell(setup) == (table_id, (1, 0))


def test_a_plain_wheel_over_a_wide_table_scrolls_the_page(setup: Setup) -> None:
    table_id = _show(setup, _big(40, 8), width=1000)
    needs_window(setup.reader, 1000, 800)
    row = _table_row(setup, table_id)
    bar = setup.reader.note_view.verticalScrollBar()
    before = bar.value()
    _wheel(row, 0, -120)
    assert bar.value() > before and row.scroll_x == 0


def test_shift_arrows_scroll_a_focused_table(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 8), width=1000, edit=False)
    row = _table_row(setup, table_id)
    setup.reader.note_view.focus_row(row)
    _press(Qt.Key.Key_Right, SHIFT)
    _press(Qt.Key.Key_Right, SHIFT)
    assert row.scroll_x == 120
    _press(Qt.Key.Key_Left, SHIFT)
    assert row.scroll_x == 60 and row.hasFocus()


def test_dragging_the_bar_scrolls_and_the_focus_stays_in_the_cell(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 8), width=1000)
    row = _table_row(setup, table_id)
    assert setup.reader.note_view.edit_cell(table_id, 2, 1)
    _drag(row, row.thumb_rect().center().toPoint(), 400)
    assert row.thumb_rect().right() == pytest.approx(row.bar_rect().right())
    assert _cell(setup) == (table_id, (2, 1))
    assert not _editor(setup).session.changed


def test_a_click_on_a_scrolled_table_lands_in_the_cell_under_it(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 8), width=1000)
    row = _table_row(setup, table_id)
    row.scroll_to_x(60)
    first = row.cell_rect(1, 0)  # half out of sight
    point = QPointF(first.right() - 12, first.center().y()).toPoint()
    QTest.mouseClick(row, LEFT, NONE, point)
    assert _cell(setup) == (table_id, (1, 0)) and row.scroll_x == 0


def test_the_current_match_scrolls_into_view(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 8), width=1000, edit=False)
    row = _table_row(setup, table_id)
    setup.reader.search.setFocus()
    _type("r2c7")
    _press(Qt.Key.Key_Return)
    QApplication.processEvents()
    assert row.current_highlight is not None
    assert row.view_rect().contains(row.span_rect(*row.highlights[0]))


# Column widths


def test_dragging_a_border_sizes_its_column(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 4))
    row = _table_row(setup, table_id)
    editor = _editor(setup)
    assert setup.reader.note_view.edit_cell(table_id, 2, 2)
    before = [row.cell_rect(0, c).width() for c in range(4)]
    border = _border(row, 1)
    _drag(row, border, -120)
    after = [row.cell_rect(0, c).width() for c in range(4)]
    assert after[0] == pytest.approx(before[0], abs=0.2)  # the left one stays
    assert after[1] == pytest.approx(before[1] - 120, abs=1.5)
    assert (
        after[2] == pytest.approx(after[3]) and after[2] > before[2] + 50
    )  # the others share the room it left
    assert _border(row, 1).x() == pytest.approx(border.x() - 120, abs=1.5)
    widths = _table(editor, table_id).widths
    assert None not in widths[:2] and widths[2:] == (None, None)
    assert _cell(setup) == (table_id, (2, 2))  # typing goes on where it was
    cell = _cell_editor(setup)
    assert cell.x() == round(row.cell_text_rect(2, 2).x())
    assert editor.session.history.undo_label == "Column width"
    _press(Qt.Key.Key_Z, CTRL)
    assert not _table(editor, table_id).sized
    assert _cell(setup) == (table_id, (2, 2))
    _press(Qt.Key.Key_Z, CTRL | SHIFT)
    assert _table(editor, table_id).widths == widths
    assert _cell(setup) == (table_id, (2, 2))


def test_a_column_stops_at_the_narrowest_width(setup: Setup) -> None:
    table_id = _show(setup, _big(3, 3))
    _drag(_table_row(setup, table_id), _border(_table_row(setup, table_id), 0), -2000)
    assert _table(_editor(setup), table_id).widths == (MIN_WIDTH, None, None)
    row = _table_row(setup, table_id)
    assert QApplication.focusWidget() is row  # nothing was typed in: the table has the focus


def test_a_drag_from_another_row_leaves_the_table_focused(setup: Setup) -> None:
    table_id = _show(setup, _big(3, 3))
    view = setup.reader.note_view
    other = next(r for r in view.rows() if r.text.startswith("Registers"))
    assert view.edit(other.node_id)
    row = _table_row(setup, table_id)
    _drag(row, _border(row, 0), 60)
    assert _table(_editor(setup), table_id).widths[0] is not None
    assert QApplication.focusWidget() is row and view.selected_ids == (table_id,)


def test_escape_gives_up_a_drag(setup: Setup) -> None:
    table_id = _show(setup, _big(3, 3))
    row = _table_row(setup, table_id)
    assert setup.reader.note_view.edit_cell(table_id, 1, 1)
    before = row.cell_rect(0, 0)
    start = _border(row, 0)
    QTest.mousePress(row, LEFT, NONE, start)
    QTest.mouseMove(row, start + QPoint(80, 0))
    assert row.cell_rect(0, 0).width() > before.width() + 50
    QTest.keyClick(row, Qt.Key.Key_Escape)
    QTest.mouseRelease(row, LEFT, NONE, start + QPoint(80, 0))
    assert row.cell_rect(0, 0) == before
    assert not _editor(setup).session.changed
    assert _cell(setup) == (table_id, (1, 1))


def test_a_double_click_fits_the_column_to_its_text(setup: Setup) -> None:
    rows = (("No.", "What it is"), ("1", "A long description of the thing " * 6), ("12", "b"))
    table_id = _show(setup, Table(rows))
    row = _table_row(setup, table_id)
    assert setup.reader.note_view.edit_cell(table_id, 1, 0)
    QTest.mouseDClick(row, LEFT, NONE, _border(row, 0))
    QApplication.processEvents()
    number = _table(_editor(setup), table_id).widths[0]
    assert number is not None and number < 4
    for r in range(3):  # no cell of it wraps
        assert row.cell_text_rect(r, 0).height() < 30
    assert _cell(setup) == (table_id, (1, 0))
    QTest.mouseDClick(row, LEFT, NONE, _border(row, 1))  # never wider than the page
    assert row.cell_rect(0, 1).width() <= row.view_rect().width() + 1


def test_borders_are_not_dragged_while_reading(setup: Setup) -> None:
    table_id = _show(setup, _big(3, 3), edit=False)
    row = _table_row(setup, table_id)
    before = row.cell_rect(0, 0)
    assert row.border_at(QPointF(_border(row, 0))) is None
    _drag(row, _border(row, 0), 60)
    assert row.cell_rect(0, 0) == before


def _pick_width(name: str, open_menu: Callable[[], object]) -> None:
    """Open the menu, then Column width > ``name``, with the keyboard."""
    done: list[str] = []

    def choose(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: choose(tries - 1))
            return
        sizes = popup.findChild(QMenu, "columnWidth")
        if sizes is None:  # the submenu is the pop-up now
            action = next(a for a in popup.actions() if a.objectName() == name)
            assert action.isEnabled()
            popup.setActiveAction(action)
            done.append(name)
            QTest.keyClick(popup, Qt.Key.Key_Return)
            return
        popup.setActiveAction(sizes.menuAction())
        QTest.keyClick(popup, Qt.Key.Key_Right)
        QTimer.singleShot(20, lambda: choose(tries - 1))

    QTimer.singleShot(0, choose)
    open_menu()
    QApplication.processEvents()
    assert done == [name]


def test_the_row_menu_sizes_the_column_of_the_cell(setup: Setup) -> None:
    table_id = _show(setup, _big(4, 4))
    view = setup.reader.note_view
    editor = _editor(setup)
    row = _table_row(setup, table_id)
    assert view.edit_cell(table_id, 1, 2)
    shown = row.shown_width(2)
    for name, less in (("narrowerColumn", 1.5), ("narrowerColumn", 3.0), ("widerColumn", 1.5)):
        _pick_width(name, view.menus.open_row_menu)
        width = _table(editor, table_id).widths[2]
        assert width == pytest.approx(shown - less, abs=0.02)
        assert _cell(setup) == (table_id, (1, 2))
    _pick_width("fitColumn", view.menus.open_row_menu)
    assert _table(editor, table_id).widths[2] == row.fitted_width(2)
    _pick_width("resetColumns", view.menus.open_row_menu)
    assert not _table(editor, table_id).sized
    assert _cell(setup) == (table_id, (1, 2))


# Lines in a cell


def test_shift_enter_starts_a_new_line_in_the_cell(setup: Setup) -> None:
    table_id = _show(setup, Table((("Name", "Notes"), ("a", ""), ("b", "last"))))
    view = setup.reader.note_view
    editor = _editor(setup)
    row = _table_row(setup, table_id)
    assert view.edit_cell(table_id, 1, 1)
    height = row.cell_rect(1, 1).height()
    _type("one")
    _press(Qt.Key.Key_Return, SHIFT)
    QApplication.processEvents()
    taller = row.cell_rect(1, 1).height()
    assert taller > height + 15  # the empty line shows at once
    _type("two")
    assert row.cell_rect(1, 1).height() == taller
    assert _table(editor, table_id).cell(1, 1) == "one\ntwo"
    assert _cell(setup) == (table_id, (1, 1))
    box, cell = _cell_editor(setup), row.cell_rect(1, 1)
    assert box.y() >= cell.top() and box.geometry().bottom() <= cell.bottom()

    _press(Qt.Key.Key_Up)  # up a line, then out of the cell
    assert _cell(setup) == (table_id, (1, 1))
    _press(Qt.Key.Key_Up)
    assert _cell(setup) == (table_id, (0, 1))
    _press(Qt.Key.Key_Return)  # Enter still goes down a column
    _press(Qt.Key.Key_Return)
    assert _cell(setup) == (table_id, (2, 1))
    assert _table(editor, table_id).cell(1, 1) == "one\ntwo"

    assert setup.reader.leave_edit_mode()
    stored = next(
        n.node
        for top in setup.repo.load_tree(editor.session.tree[table_id].note_id)
        for n in top.walk()
        if n.node.id == table_id
    )
    assert Table.from_json(stored.content).cell(1, 1) == "one\ntwo"
    assert table_id in {hit.id for hit in setup.repo.search("two")}


def test_a_match_after_a_line_break_is_lit_in_its_own_cell(setup: Setup) -> None:
    table_id = _show(setup, Table((("a\nneedle", "b"), ("c", "needle"))), edit=False)
    row = _table_row(setup, table_id)
    setup.reader.search.setFocus()
    _type("needle")
    QApplication.processEvents()
    assert len(row.highlights) == 2
    first, second = (row.span_rect(*span) for span in row.highlights)
    assert row.cell_rect(0, 0).contains(first) and row.cell_rect(1, 1).contains(second)
    assert first.top() > row.cell_text_rect(0, 0).center().y() - 2  # on the second line


def test_pasted_text_keeps_its_lines(setup: Setup) -> None:
    table_id = _show(setup, Table((("a", "b"),)))
    assert setup.reader.note_view.edit_cell(table_id, 0, 1)
    data = QMimeData()
    data.setText("\none\ttwo\r\nthree\r\n")
    _cell_editor(setup).insertFromMimeData(data)
    assert _table(_editor(setup), table_id).cell(0, 1) == "b\none two\nthree"
    assert _cell(setup) == (table_id, (0, 1))
