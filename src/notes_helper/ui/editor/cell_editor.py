"""The text box that edits one table cell in place (task 6.9).

It is the inline editor (task 4.1) with a table's keys: a cell is plain text, so there is no
formatting and no split or merge. Instead:

- Tab and Shift+Tab go to the next and previous cell; Tab in the last cell adds a row;
- Enter goes to the cell below (past the last row, to the row after the table);
- Shift+Enter starts a new line in the cell (task 8.12);
- Up on the first line and Down on the last go to the cell above or below, and past the
  table's edge to the row above or below it;
- pasted text keeps its lines, and a pasted picture is refused;
- Ctrl/Cmd+Z, Shift+Ctrl/Cmd+Z and Ctrl/Cmd+S stay the note's; Escape stops editing;
- its context menu (right-click, or the Menu key) holds the text box's own actions (cut,
  copy, paste) and then the table's, which ``extend_menu`` adds.

Its ``position`` is the cursor's place in the table's cell text (``Table.cell_text``), as
every editor's position is a place in its row's text, so the view and undo find the cell
again after a redraw.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, cast

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QColor, QFont, QKeyEvent, QTextCursor, QWheelEvent
from PySide6.QtWidgets import QWidget

from notes_helper.core.marks import Marks
from notes_helper.core.table import Widths, clean_cell
from notes_helper.ui.editor.inline_editor import EditorHost, InlineEditor


class CellHost(EditorHost, Protocol):
    """What the cell editor asks of the note being edited, besides an editor's keys."""

    def cell_edited(self, node_id: int, row: int, column: int, text: str) -> None: ...

    def cell_tab(self, node_id: int, row: int, column: int, *, forward: bool) -> None: ...

    def cell_vertical(self, node_id: int, row: int, column: int, step: int, x: int) -> bool:
        """Up or Down out of a cell (``step`` -1 or 1); False if there is nowhere to go."""
        ...

    # The table's row menu (``NoteView``): each one undo step, then the cursor in ``cell``.

    def insert_table_row(self, node_id: int, index: int, cell: tuple[int, int]) -> bool: ...

    def remove_table_row(self, node_id: int, index: int) -> bool: ...

    def insert_table_column(self, node_id: int, index: int, cell: tuple[int, int]) -> bool: ...

    def remove_table_column(self, node_id: int, index: int, row: int) -> bool: ...

    def set_table_header(self, node_id: int, header: bool, cell: tuple[int, int]) -> bool: ...

    def set_table_widths(self, node_id: int, widths: Widths, cell: tuple[int, int] | None) -> bool:
        """The columns' widths (task 8.12). ``cell`` None (a border was dragged): the focus
        is the page's to put back."""
        ...


class CellEditor(InlineEditor):
    def __init__(self, host: CellHost, parent: QWidget | None = None) -> None:
        super().__init__(host, parent)
        self._cell_host = host
        self._row = 0
        self._column = 0
        self._offset = 0  # where the cell starts in the table's cell text
        self.setTabChangesFocus(False)  # Tab moves between cells
        # ``extend_menu`` adds the table's rows and columns actions (``NoteView``).

    def set_host(self, host: EditorHost) -> None:
        """Report to ``host`` from now on: a ``CellHost``."""
        super().set_host(host)
        self._cell_host = cast(CellHost, host)

    @property
    def cell(self) -> tuple[int, int]:
        return self._row, self._column

    def start_cell(
        self,
        node_id: int,
        row: int,
        column: int,
        offset: int,
        text: str,
        font: QFont,
        colour: QColor,
        leading: int,
    ) -> None:
        """Edit cell (``row``, ``column``) of table ``node_id``, which starts at ``offset``
        of the table's cell text."""
        self._row, self._column, self._offset = row, column, offset
        self.start(node_id, text, font, colour, leading, formatting=False)

    @property
    def position(self) -> int:
        return self._offset + self.textCursor().position()

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None) -> None:
        """``spans`` index the table's cell text: show the ones in this cell."""
        size = len(self.toPlainText())
        mine: list[tuple[int, int]] = []
        now: int | None = None
        for index, (start, length) in enumerate(spans):
            begin = max(start - self._offset, 0)
            end = min(start + length - self._offset, size)
            if end > begin:
                if index == current:
                    now = len(mine)
                mine.append((begin, end - begin))
        super().set_highlights(mine, now)

    # Input

    def _on_text_changed(self) -> None:
        if self._loading or self._node_id is None:
            return
        text = self.toPlainText()
        clean = clean_cell(text)
        if clean != text:  # a tab slipped in (a drop, an input method)
            position = self.textCursor().position()
            self.set_text(clean)
            self.set_cursor(min(position, len(clean)))
        self._change_look(self._restyle_languages)
        self._cell_host.cell_edited(self._node_id, self._row, self._column, clean)

    def _edit_key(self, event: QKeyEvent, node_id: int) -> bool:
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        shift = mods == Qt.KeyboardModifier.ShiftModifier
        host = self._cell_host
        if key == Qt.Key.Key_Tab and not mods:
            host.cell_tab(node_id, self._row, self._column, forward=True)
            return True
        if key == Qt.Key.Key_Backtab or (key == Qt.Key.Key_Tab and shift):
            host.cell_tab(node_id, self._row, self._column, forward=False)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if shift:
                self.textCursor().insertText("\n")
            elif not mods:
                host.cell_vertical(node_id, self._row, self._column, 1, self.cursor_x())
            return True
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not mods:
            up = key == Qt.Key.Key_Up
            probe = QTextCursor(self.textCursor())
            move = QTextCursor.MoveOperation.Up if up else QTextCursor.MoveOperation.Down
            if probe.movePosition(move):
                return False  # still inside this cell
            step = -1 if up else 1
            return host.cell_vertical(node_id, self._row, self._column, step, self.cursor_x())
        if key == Qt.Key.Key_Escape and not mods:
            host.stop_editing()
            return True
        return False

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()  # the table scrolls sideways, or the page up and down

    def _report_replaced(self, node_id: int, text: str, label: str) -> None:
        """Subscripts or superscripts in a cell (task 7.20): the cell's text, as an undo
        step of its own between the typing around it."""
        host = self._cell_host
        host.typing_paused()
        host.cell_edited(node_id, self._row, self._column, text)
        host.typing_paused()

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        return source.hasText()

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Text keeps its lines, but not an empty one at its end (a spreadsheet's copy
        has it); a picture has no place in a cell."""
        if source.hasText():
            self.textCursor().insertText(clean_cell(source.text()).rstrip("\n"))

    @property
    def marks(self) -> Marks:
        return ()
