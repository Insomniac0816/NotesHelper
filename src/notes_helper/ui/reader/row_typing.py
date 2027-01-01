"""Typing in the rows of a note (task 4.1): one editor, moved to whichever row is being edited.
A table's cells have an editor of their own (task 6.9), and a place in a table is a place in its
cell text, so focus, undo and search find the cell as they find a place in text.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import (
    QRegion,
)

from notes_helper.core.model import NodeType
from notes_helper.core.table import Widths
from notes_helper.ui.editor.cell_editor import CellEditor, CellHost
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.reader.view_part import ViewPart

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


class NoteHost(CellHost, Protocol):
    """What the page asks of the note being edited: an editor's and a cell's keys, and
    typed equations (task 7.24)."""

    def is_equation_picture(self, node_id: int) -> bool:
        """An imported equation picture, which "Type this equation..." can turn into one."""

    def equation_confirmed(
        self, node_id: int | None, host_id: int, source: str, *, picture: bool
    ) -> bool:
        """Enter in the equation editor: insert ``source`` after row ``host_id`` (no
        ``node_id``), change equation ``node_id``, or (``picture``) turn picture
        ``node_id`` into it. One undo step, then the focus on the equation row. False if
        nothing changed."""


class RowTyping(ViewPart):
    """The editors, and the row they are in."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self._symbol_names = True  # typed LaTeX names become symbols (task 7.22)
        self._editor: InlineEditor | None = None  # the one in use, or last used
        self.text_editor: InlineEditor | None = None  # for a row's text
        self.cell_editor: CellEditor | None = None  # for a table cell (task 6.9)
        self._editor_row: NodeRow | None = None

    def set_symbol_names(self, on: bool) -> None:
        """Typed LaTeX names (\\sigma) become symbols (on), or stay as typed (task 7.22)."""
        self._symbol_names = on
        for editor in (self.text_editor, self.cell_editor):
            if editor is not None:
                editor.symbol_names = on

    @property
    def editor(self) -> InlineEditor | None:
        """The inline editor, once something has been edited."""
        return self._editor

    @property
    def editing_row(self) -> NodeRow | None:
        """The row whose text is being edited, if any."""
        return self._editor_row

    def edit_row(self, row: NodeRow, point: QPointF | None) -> None:
        """RowHost: edit the row's text, the cursor at ``point`` or the end. A plain
        click or Enter selects that row alone. A click on an equation only focuses it:
        its source opens on a double-click (``open_equation``). So does a click on a
        graph's or chart's drawing (``open_graph``); its caption is edited like any text."""
        self.view.select_only(row)
        on_graph = isinstance(row, GraphRow) and point is not None and row.on_drawing(point)
        if isinstance(row, EquationRow) or on_graph:
            self.release_editor()
            self.view.focus_row(row)
            return
        if isinstance(row, TableRow):
            r, c = row.cell_at(point) if point is not None else row.cell
            scrolled = row.scroll_x
            editor = self._open_editor(row, (r, c))
            if editor is not None and point is not None:
                point = point - QPointF(row.scroll_x - scrolled, 0)  # the cell came into view
                editor.set_cursor_at((point - QPointF(editor.pos())).toPoint())
            return
        if point is None:
            self.edit(row.node_id)
            return
        editor = self._open_editor(row)
        if editor is not None:
            local = point - QPointF(editor.pos())
            editor.set_cursor_at(local.toPoint())

    def edit(
        self,
        node_id: int,
        position: int | None = None,
        *,
        x: int | None = None,
        last_line: bool = False,
    ) -> bool:
        """Edit the node's text with the cursor at ``position`` (None: the end), or on
        its first (or ``last_line``) line nearest ``x``. Collapsed nodes above it open.
        False if the note has no such node or the view is not in edit mode."""
        row = self.view.row(node_id) if self.view.editing else None
        if row is None:
            return False
        if node_id in self.page.hidden:
            self.view.set_collapsed_ids(self.page.collapsed - self.page.ancestors(node_id))
        if isinstance(row, EquationRow):  # no text to type in: the row takes the focus
            self.release_editor()
            self.view.focus_row(row)
            return True
        if isinstance(row, TableRow):
            return self._edit_table(row, position, x=x, last_line=last_line)
        editor = self._open_editor(row)
        if editor is None:
            return False
        if x is not None:
            editor.set_cursor_on_line(x, last=last_line)
        else:
            editor.set_cursor(len(row.text) if position is None else position)
        return True

    def _edit_table(
        self, row: TableRow, position: int | None, *, x: int | None, last_line: bool
    ) -> bool:
        """``edit`` for a table: ``position`` is a place in its cell text (None: the end
        of the last cell); coming from above or below (``x``), the first or last row's
        cell under ``x``."""
        table = row.table
        if x is not None:  # ``x`` is from the left of ``editor_rect``: the cell edited last
            r = table.row_count - 1 if last_line else 0
            left = row.editor_rect().left() + x
            c = row.cell_at(QPointF(left, row.cell_rect(r, 0).center().y()))[1]
            scrolled = row.scroll_x
            editor = self._open_editor(row, (r, c))
            if editor is None:
                return False
            left -= row.scroll_x - scrolled
            editor.set_cursor_on_line(round(left - row.editor_rect().left()), last=last_line)
            return True
        if position is None:
            r, c, at = table.row_count - 1, table.column_count - 1, len(table.rows[-1][-1])
        else:
            r, c, at = table.cell_at(position)
        editor = self._open_editor(row, (r, c))
        if editor is None:
            return False
        editor.set_cursor(at)
        return True

    def edit_table(self, node_id: int) -> bool:
        """Edit the cell of a table edited last. Nothing moves if it is edited now."""
        row = self.view.row(node_id)
        if isinstance(row, TableRow) and self._editor_row is row and self._editor is not None:
            self._editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        return isinstance(row, TableRow) and self.edit_cell(node_id, *row.cell)

    def edit_cell(self, node_id: int, row: int, column: int, at: int | None = None) -> bool:
        """Edit a table's cell, the cursor at ``at`` in its text (None: the end)."""
        table_row = self.view.row(node_id)
        if not isinstance(table_row, TableRow):
            return False
        table = table_row.table
        row = min(max(row, 0), table.row_count - 1)
        column = min(max(column, 0), table.column_count - 1)
        text = table.cell(row, column)
        return self._edit_table(
            table_row,
            table.offset_of(row, column) + (len(text) if at is None else at),
            x=None,
            last_line=False,
        )

    def _editor_for(self, row: NodeRow, host: CellHost) -> InlineEditor:
        """The editor that fits the row: the cell editor for a table, else the text one.
        The other one stops editing."""
        if isinstance(row, TableRow):
            if self.cell_editor is None:
                self.cell_editor = CellEditor(host)
                self.cell_editor.extend_menu = self.view.menus.cell_menu
                self.cell_editor.cursorPositionChanged.connect(self._show_cell)
            editor: InlineEditor = self.cell_editor
        else:
            if self.text_editor is None:
                self.text_editor = InlineEditor(host)
                self.text_editor.extend_menu = self.view.menus.text_menu
                self.text_editor.link_broken = self.view.links.link_broken
                self.text_editor.link_tip = self.view.links.link_tip
                self.text_editor.follow_link = self._follow_from_text
            self.text_editor.link_choices = self.view.link_choices
            editor = self.text_editor
        editor.symbol_names = self._symbol_names
        editor.fonts = self.view.fonts
        if self._editor is not None and self._editor is not editor:
            self._editor.finish()
            self._editor.setParent(self.view)
        self._editor = editor
        return editor

    def _follow_from_text(self, target: int) -> None:
        if self._editor_row is not None:
            self.view.links.follow_link(self._editor_row, target)

    def _open_editor(
        self, row: NodeRow, cell: tuple[int, int] | None = None
    ) -> InlineEditor | None:
        host = self.view.editor_host
        if host is None or not self.view.editing:
            return None
        editor = self._editor_for(row, host)
        editor.set_host(host)
        old = self._editor_row
        if old is not None and old is not row:
            old.set_editor_active(False)
        self._editor_row = row
        self.view.set_current(row)
        if editor.parent() is not row:
            editor.setParent(row)
        if isinstance(row, TableRow) and isinstance(editor, CellEditor):
            if cell is not None and cell != row.cell:
                host.typing_paused()  # typing in another cell is a new undo step
            r, c = cell if cell is not None else row.cell
            row.set_cell(r, c)
            r, c = row.cell
            table = row.table
            editor.start_cell(
                row.node_id,
                r,
                c,
                table.offset_of(r, c),
                table.cell(r, c),
                row.cell_font(r),
                row.text_colour(),
                row.leading,
            )
        else:
            editor.start(
                row.node_id,
                row.text,
                row.text_font,
                row.text_colour(),
                row.leading,
                row.marks,
                formatting=row.item.node.type is not NodeType.IMAGE,
            )
        row.set_editor_active(True)
        if isinstance(row, TableRow):
            row.show_cell()
        self.sync_editor()
        self.view.paint_editor_matches()
        editor.show()
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        if isinstance(row, TableRow):
            self._ensure_cell_visible(row)
        else:
            self.view.bring_row(row)
        return editor

    def _ensure_cell_visible(self, row: TableRow) -> None:
        """Scroll just enough to show the cell being edited. Showing the whole table would
        jump to its top whenever it is taller than what is in view."""
        box = row.cell_rect(*row.cell).toAlignedRect()
        margin = min(box.height() // 2 + 48, self.view.viewport().height() // 2)
        self.view.ensureVisible(0, self.view.row_y(row) + box.center().y(), 0, margin)

    def sync_editor(self) -> None:
        """Fit the editor to its row again: the row's text changed or it was resized."""
        editor, row = self._editor, self._editor_row
        if editor is None or row is None:
            return
        self.page.settle()
        rect = row.editor_rect()
        # The editor's top margin holds the half leading above the first line, as the row.
        height = max(round(rect.height()) + row.leading // 2, editor.content_height())
        editor.place(QRect(round(rect.x()), round(rect.y()), round(rect.width()), height))
        if isinstance(row, TableRow):
            self._clip_editor(editor, row)

    def _clip_editor(self, editor: InlineEditor, row: TableRow) -> None:
        """Show only the part of the cell editor inside the table, which may be scrolled
        sideways. It is never hidden, or typing would lose the focus."""
        place = editor.geometry()
        seen = place.intersected(row.view_rect().toAlignedRect())
        if seen == place:
            editor.clearMask()
        elif seen.isEmpty():
            editor.setMask(QRegion(-1, -1, 1, 1))  # an empty mask would show all of it
        else:
            editor.setMask(QRegion(seen.translated(-place.topLeft())))

    def _show_cell(self) -> None:
        """The cursor moved in a cell (typing, or a key): scroll the table sideways to it."""
        editor, row = self.cell_editor, self._editor_row
        if editor is None or self._editor is not editor or editor.node_id is None:
            return
        if isinstance(row, TableRow) and row.editor_active and editor.cell == row.cell:
            row.show_cell(editor.cursorRect().center().x())

    def table_moved(self, row: NodeRow) -> None:
        """RowHost: the table scrolled sideways, or its columns changed width."""
        if self._editor_row is row:
            self.sync_editor()

    def table_released(self, row: NodeRow, widths: Widths | None) -> None:
        """RowHost: the mouse let go of a table's scroll bar or of a column's border. The
        focus goes back to the text being typed in; else it is on the table."""
        host = self.view.editor_host
        resizing = widths is not None and host is not None and self.view.editing
        if resizing and self._editor_row is not row:
            self.release_editor()
        editor = self._editor if self._editor_row is not None else None
        if editor is not None:
            editor.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.view.select_only(row)
            self.view.focus_row(row)
        if resizing and host is not None and widths is not None:
            top = self.view.verticalScrollBar().value()
            host.set_table_widths(row.node_id, widths, None)
            self.view.verticalScrollBar().setValue(top)  # not to the cell being edited

    def close_editor(self) -> None:
        """Stop editing text; the row that was edited keeps the focus."""
        row = self._editor_row
        self.release_editor()
        if row is not None:
            self.view.focus_row(row)

    def release_editor(self) -> None:
        editor, row = self._editor, self._editor_row
        self._editor_row = None
        if row is not None:
            row.set_editor_active(False)
        if editor is not None:
            editor.finish()
            editor.setParent(self.view)  # out of a row that may be deleted
