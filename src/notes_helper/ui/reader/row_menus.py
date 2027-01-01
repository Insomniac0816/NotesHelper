"""The menus of a row, of its text and of a table's cell.

Links to the PDF (task 8.16): in edit mode, while ``can_link_pages`` says the note has a PDF
to link to, a row's menu (and the text menu while typing in it) offers "Link to PDF
page...", or "Change page..." and "Unlink", for the row or the selection it is in
(``link_requested``, ``unlink_requested``).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import QPoint, QPointF, QTimer
from PySide6.QtWidgets import (
    QMenu,
)

from notes_helper.core import marks
from notes_helper.core.callout import CALLOUT_TYPES
from notes_helper.core.drawing import DrawingKind
from notes_helper.core.links import (
    count_text,
)
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.page_link import UNLINK_LABEL, link_choices
from notes_helper.core.table import MAX_WIDTH, MIN_WIDTH
from notes_helper.core.toolbar import (
    CARD_LABEL,
    CHART_LABEL,
    DIAGRAM_LABEL,
    EDIT_CAPTION_LABEL,
    EDIT_CHART_LABEL,
    EDIT_DIAGRAM_LABEL,
    EDIT_EQUATION_LABEL,
    EDIT_GRAPH_LABEL,
    EQUATION_LABEL,
    GRAPH_LABEL,
    HIDE_LABEL,
    MOVE_UNDER_LABEL,
    NO_CARD_LABEL,
    SAVE_GRAPH_LABEL,
    SHOW_LABEL,
    TABLE_CHART_LABEL,
    TYPE_EQUATION_LABEL,
)
from notes_helper.ui.callouts import CalloutMenu
from notes_helper.ui.reader.backlinks import BacklinksPanel
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.picture_row import ImageRow
from notes_helper.ui.reader.row_look import (
    RowKind,
)
from notes_helper.ui.reader.row_typing import NoteHost
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.reader.view_part import ViewPart
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.themed import set_icon

if TYPE_CHECKING:
    pass

EDIT_DRAWING_LABELS: Final = {
    DrawingKind.GRAPH: EDIT_GRAPH_LABEL,
    DrawingKind.CHART: EDIT_CHART_LABEL,
    DrawingKind.DIAGRAM: EDIT_DIAGRAM_LABEL,
}
FOCUS_ON_TEXT: Final = "Focus on section"  # focus mode (task 6.2: hoisting in the code)
STEP_OUT_TEXT: Final = "Step out one level"
LEAVE_FOCUS_TEXT: Final = "Leave focus mode"
DRILL_BRANCH_TEXT: Final = "Drill this branch"  # task 8.8
WIDTH_STEP: Final = 1.5  # Column width > Narrower or Wider, times the text size


def card_count(forest: Sequence[TreeNode]) -> int:
    """How many rows of ``forest`` are flashcards: made one, and with an answer under them."""
    return sum(
        item.node.style.card is True and bool(item.children)
        for root in forest
        for item in root.walk()
    )


def cards_text(count: int) -> str:
    return f"{count} card{'' if count == 1 else 's'}"


class RowMenus(ViewPart):
    """Makes and opens a row's menu. What an entry asks for, the view's signals pass on."""

    def row_menu(self, row: NodeRow) -> QMenu:
        """The context menu of a row: focus mode on it, or step back out."""
        menu = QMenu(self.view)
        menu.setObjectName("rowMenu")
        hoist = menu.addAction(FOCUS_ON_TEXT)
        leaf = isinstance(row, (TableRow, EquationRow))
        hoist.setEnabled(row.node_id != self.view.hoist and not leaf)
        hoist.triggered.connect(lambda: self.view.hoist_requested.emit(row.node_id))
        if self.view.hoist is not None:
            parent = self.view.hoist_path[-2] if len(self.view.hoist_path) > 1 else None
            out = menu.addAction(STEP_OUT_TEXT)
            out.triggered.connect(lambda: self.view.hoist_requested.emit(parent))
            whole = menu.addAction(LEAVE_FOCUS_TEXT)
            whole.triggered.connect(lambda: self.view.hoist_requested.emit(None))
        self._note_link_actions(menu, row)
        self._card_actions(menu, row)
        if self.view.editing and row.item.node.type is NodeType.LINE:
            chosen = self.view.selected_ids if row.node_id in self.view.selection else ()
            ids, pill = self.pill_toggle(chosen or (row.node_id,))
            menu.addSeparator()
            toggle = menu.addAction("Show as plain text" if not pill else "Show as pill")
            toggle.setObjectName("togglePill")
            toggle.triggered.connect(lambda: self.view.pill_requested.emit(ids, pill))
            if any(self.page.by_id[i].item.node.style.pill is not None for i in ids):
                auto = menu.addAction("Pill: automatic")
                auto.setObjectName("autoPill")
                auto.triggered.connect(lambda: self.view.pill_requested.emit(ids, None))
        if self.view.editing and row.item.node.type in CALLOUT_TYPES:
            self._callout_actions(menu, row)
        if self.view.editing and isinstance(row, TableRow):
            self._table_actions(menu, row)
        if self.view.editing and isinstance(row, GraphRow):
            self._graph_actions(menu, row)
        if self.view.editing:
            self._equation_actions(menu, row)
            self._move_action(menu, row)
            self._link_actions(menu, row)
        if self.view.editing and not isinstance(row, (TableRow, ImageRow)):
            self._hide_action(menu, row)
        return menu

    def _card_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Reading and edit mode (task 8.8): the row as a flashcard, or no longer, in edit
        mode with the selected rows if it is one of them; and a drill of the cards in its
        branch. Not on a table or an equation, which have no rows under them."""
        if not self.view.can_make_cards() or isinstance(row, (TableRow, EquationRow)):
            return
        chosen = self.view.editing and row.node_id in self.view.selection
        ids = self.view.selected_ids if chosen else (row.node_id,)
        able = [r for i in ids if (r := self.page.by_id.get(i)) is not None and r.has_children]
        text = NO_CARD_LABEL if able and all(r.is_card for r in able) else CARD_LABEL
        menu.addSeparator()
        make = menu.addAction(f"{text}\t{tip_keys('flashcard')}")
        make.setObjectName("makeCard")
        set_icon(make, "cards", "text")
        make.triggered.connect(lambda: self.view.card_requested.emit(ids))
        count = card_count([row.item])
        if count:
            drill = menu.addAction(f"{DRILL_BRANCH_TEXT}\t{cards_text(count)}")
            drill.setObjectName("drillBranch")
            set_icon(drill, "cards", "text")
            drill.triggered.connect(lambda: self.view.drill_requested.emit(row.node_id))

    def _callout_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 8.13): box the row, or the selected rows if it is one of them."""
        ids = self.view.selected_ids if row.node_id in self.view.selection else (row.node_id,)
        menu.addSeparator()
        callouts = CalloutMenu(lambda preset: self.view.callout_requested.emit(ids, preset), menu)
        callouts.show_state(self.view.callout_state(ids))
        menu.addMenu(callouts)

    def _equation_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 7.24): a new equation after the row, the row's own equation, or
        an imported equation picture typed as one."""
        host = self.view.editor_host
        if host is None:
            return
        menu.addSeparator()
        if isinstance(row, EquationRow):
            change = menu.addAction(EDIT_EQUATION_LABEL)
            change.setObjectName("editEquation")
            set_icon(change, "equation", "text")
            change.triggered.connect(lambda: self.view.equations.open_equation(row))
        elif host.is_equation_picture(row.node_id):
            typed = menu.addAction(TYPE_EQUATION_LABEL)
            typed.setObjectName("typeEquation")
            set_icon(typed, "equation", "text")
            typed.triggered.connect(lambda: self.view.equations.type_picture_equation(row.node_id))
        add = menu.addAction(EQUATION_LABEL)
        add.setObjectName("insertEquation")
        if not isinstance(row, EquationRow) and not host.is_equation_picture(row.node_id):
            set_icon(add, "equation", "text")
        add.triggered.connect(lambda: self.view.equations.new_equation(row.node_id))
        # What the row is already has its icon beside its own Edit entry.
        drawn = row.drawing_kind if isinstance(row, GraphRow) else None
        graph = menu.addAction(GRAPH_LABEL)
        graph.setObjectName("insertGraph")
        if drawn is not DrawingKind.GRAPH:
            set_icon(graph, "graph", "text")
        graph.triggered.connect(lambda: self.view.new_graph_requested.emit(row.node_id))
        chart = menu.addAction(CHART_LABEL)
        chart.setObjectName("insertChart")
        if not isinstance(row, TableRow) and drawn is not DrawingKind.CHART:
            set_icon(chart, "chart", "text")
        chart.triggered.connect(lambda: self.view.new_chart_requested.emit(row.node_id))
        diagram = menu.addAction(DIAGRAM_LABEL)
        diagram.setObjectName("insertDiagram")
        if drawn is not DrawingKind.DIAGRAM:
            set_icon(diagram, "diagram", "text")
        diagram.triggered.connect(lambda: self.view.new_diagram_requested.emit(row.node_id))

    def _graph_actions(self, menu: QMenu, row: GraphRow) -> None:
        """Edit mode, on a graph (task 8.10), a chart (task 9.21) or a diagram (task 9.25):
        change it, its caption, or keep a copy of a graph."""
        node_id, kind = row.node_id, row.drawing_kind
        menu.addSeparator()
        change = menu.addAction(f"{EDIT_DRAWING_LABELS[kind]}\tEnter")
        change.setObjectName(f"edit{kind.capitalize()}")
        set_icon(change, kind.value, "text")
        change.triggered.connect(lambda: self._ask_for_drawing(row))
        caption = menu.addAction(f"{EDIT_CAPTION_LABEL}\tF2")
        caption.setObjectName("editCaption")
        set_icon(caption, "rename", "text")
        caption.triggered.connect(lambda: self.view.typing.edit_row(row, None))
        if kind is not DrawingKind.GRAPH:
            return
        keep = menu.addAction(SAVE_GRAPH_LABEL)
        keep.setObjectName("saveGraph")
        set_icon(keep, "save", "text")
        keep.triggered.connect(lambda: self.view.graph_save_requested.emit(node_id))

    def open_graph(self, row: NodeRow) -> None:
        """RowHost: Enter or a double-click on a graph, a chart or a diagram: it alone is
        selected, and the reader opens the graph sketcher or the pop-up of the others on it."""
        if isinstance(row, GraphRow) and self.view.editing:
            self.view.select_only(row)
            self.view.typing.release_editor()
            self.view.focus_row(row)
            self._ask_for_drawing(row)

    def _ask_for_drawing(self, row: GraphRow) -> None:
        if row.is_chart:
            self.view.chart_requested.emit(row.node_id)
        elif row.diagram is not None:
            self.view.diagram_requested.emit(row.node_id)
        else:
            self.view.graph_requested.emit(row.node_id)

    def exec_row_menu(self, row: NodeRow, at: QPoint) -> None:
        """Show the row's menu at ``at`` until it closes, then delete it: one is made for
        every opening, and they piled up during a long session (task 7.1)."""
        menu = self.row_menu(row)
        menu.exec(at)
        menu.deleteLater()

    def _note_link_actions(self, menu: QMenu, row: NodeRow) -> None:
        """A row's menu: follow each of its links, and open or close the list of links to it."""
        found = self.view.links.links_of(row)
        panel = row.panel
        if not found and not isinstance(panel, BacklinksPanel):
            return
        menu.addSeparator()
        self.view.links.note_link_entries(menu, row, found)
        if isinstance(panel, BacklinksPanel):
            count = count_text(len(self.view.links.backlinks.get(row.node_id, ())))
            label = f"{'Hide' if panel.is_open else 'Show'} {count} to this"
            action = menu.addAction(label)
            action.setObjectName("showBacklinks")
            action.triggered.connect(lambda: QTimer.singleShot(0, panel, panel.toggle))

    def _hide_action(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode, on a highlight (task 6.17): hide it in study mode, or show it. While
        typing in the row it acts on the highlight at the cursor, else on the highlights
        of the selected rows (or of this row)."""
        editor = self.view.typing.editor
        typing = editor is not None and self.view.typing.editing_row is row and row.editor_active
        ids: tuple[int, ...] | None = None
        if typing and editor is not None:
            state = editor.hidden_state()
        else:
            chosen = self.view.selected_ids if row.node_id in self.view.selection else ()
            ids = chosen or (row.node_id,)
            known = [
                marks.hidden_state(r.marks, len(r.text), 0, len(r.text))
                for r in (self.page.by_id[i] for i in ids if i in self.page.by_id)
                if r.item.node.type is not NodeType.IMAGE
            ]
            states = [k for k in known if k is not None]
            state = all(states) if states else None
        if state is None:
            return
        menu.addSeparator()
        action = menu.addAction(SHOW_LABEL if state else HIDE_LABEL)
        action.setObjectName("toggleHidden")
        set_icon(action, "eye" if state else "eye_off", "text")
        action.triggered.connect(lambda: self.view.hide_requested.emit(ids))

    def _move_action(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 8.30): Move under… for the row, or the selected rows if it is
        one of them. Its button leaves the edit bar first when there is little room."""
        ids = self.view.selected_ids if row.node_id in self.view.selection else (row.node_id,)
        menu.addSeparator()
        move = menu.addAction(f"{MOVE_UNDER_LABEL}\t{tip_keys('move_under')}")
        move.setObjectName("moveUnder")
        set_icon(move, "move_under", "text")
        move.triggered.connect(lambda: self.view.move_under_requested.emit(ids))

    def _link_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode, in a note with its PDF (task 8.16): link the row, or the selected rows
        if it is one of them, to a page of the PDF, change the page, or unlink."""
        if not self.view.can_link_pages():
            return
        node_id = row.node_id
        ids = self.view.selected_ids if node_id in self.view.selection else (node_id,)
        choices = link_choices([self.page.by_id[i].item.node.source_page for i in ids])
        menu.addSeparator()
        link = menu.addAction(choices.label)
        link.setObjectName("linkPage")
        set_icon(link, "view_pdf", "text")
        link.triggered.connect(lambda: self.view.link_requested.emit(ids, node_id))
        if choices.unlink:
            unlink = menu.addAction(UNLINK_LABEL)
            unlink.setObjectName("unlinkPage")
            unlink.triggered.connect(lambda: self.view.unlink_requested.emit(ids, node_id))

    def text_menu(self, menu: QMenu) -> None:
        """The text editor's own menu (cut, copy, paste) gets the flashcard entries, Move
        under… and the links to the PDF, as a row just typed opens this menu, and the eye
        toggle."""
        row = self.view.typing.editing_row
        if row is None or not self.view.editing:
            return
        self._note_link_actions(menu, row)
        self._card_actions(menu, row)
        self._move_action(menu, row)
        self._link_actions(menu, row)
        if not isinstance(row, (TableRow, ImageRow)):
            self._hide_action(menu, row)

    def _table_actions(self, menu: QMenu, row: TableRow) -> None:
        """Edit mode: a table's rows, columns and header row, around the cell being (or
        last) edited. Each is one undo step; the cursor goes back to a cell after it."""
        host = self.view.editor_host
        if host is None:
            return
        node_id, (r, c), table = row.node_id, row.cell, row.table
        menu.addSeparator()
        items: list[tuple[str, str, bool, Callable[[], object]]] = [
            (
                "rowAbove",
                "Insert row above",
                True,
                lambda: host.insert_table_row(node_id, r, (r, c)),
            ),
            (
                "rowBelow",
                "Insert row below",
                True,
                lambda: host.insert_table_row(node_id, r + 1, (r + 1, c)),
            ),
            (
                "deleteRow",
                "Delete row",
                table.row_count > 1,
                lambda: host.remove_table_row(node_id, r),
            ),
            (
                "columnLeft",
                "Insert column left",
                True,
                lambda: host.insert_table_column(node_id, c, (r, c)),
            ),
            (
                "columnRight",
                "Insert column right",
                True,
                lambda: host.insert_table_column(node_id, c + 1, (r, c + 1)),
            ),
            (
                "deleteColumn",
                "Delete column",
                table.column_count > 1,
                lambda: host.remove_table_column(node_id, c, r),
            ),
        ]
        for name, text, enabled, act in items:
            action = menu.addAction(text)
            action.setObjectName(name)
            action.setEnabled(enabled)
            action.triggered.connect(act)
            if name == "deleteRow":
                menu.addSeparator()
        menu.addSeparator()
        header = menu.addAction("Header row")
        header.setObjectName("headerRow")
        header.setCheckable(True)
        header.setChecked(table.header)
        header.triggered.connect(lambda on: host.set_table_header(node_id, on, (r, c)))
        self._width_actions(menu, row, host)
        menu.addSeparator()
        chart = menu.addAction(TABLE_CHART_LABEL)
        chart.setObjectName("makeChart")
        set_icon(chart, "chart", "text")
        chart.triggered.connect(lambda: self.view.table_chart_requested.emit(node_id))

    def _width_actions(self, menu: QMenu, row: TableRow, host: NoteHost) -> None:
        """Column width (task 8.12): what dragging a border does, from the keyboard, for the
        column of the cell being (or last) edited."""
        node_id, cell, table = row.node_id, row.cell, row.table
        column = cell[1]
        shown = row.shown_width(column)

        def set_width(width: float) -> None:
            widths = list(table.widths)
            widths[column] = width
            host.set_table_widths(node_id, tuple(widths), cell)

        sizes = menu.addMenu("Column width")
        sizes.setObjectName("columnWidth")
        items: list[tuple[str, str, bool, Callable[[], object]]] = [
            (
                "narrowerColumn",
                "Narrower",
                shown > MIN_WIDTH,
                lambda: set_width(shown - WIDTH_STEP),
            ),
            ("widerColumn", "Wider", shown < MAX_WIDTH, lambda: set_width(shown + WIDTH_STEP)),
            (
                "fitColumn",
                "Fit to text",
                table.widths[column] != row.fitted_width(column),
                lambda: set_width(row.fitted_width(column)),
            ),
            (
                "resetColumns",
                "Reset all columns",
                table.sized,
                lambda: host.set_table_widths(node_id, (None,) * table.column_count, cell),
            ),
        ]
        for name, text, enabled, act in items:
            action = sizes.addAction(text)
            action.setObjectName(name)
            action.setEnabled(enabled)
            action.triggered.connect(act)

    def open_row_menu(self) -> bool:
        """Ctrl/Cmd+Shift+F10 (task 6.5): the menu of the row being typed in, else of the
        current row, below the start of its text, as the Menu key opens it on a row.
        While typing, the Menu key opens the text menu instead. When the menu closes the
        focus goes back where it was. False if there is no row to open it on."""
        row = self.view.typing.editing_row if self.view.typing.editor is not None else None
        if row is None:
            row = self.view.current_row
        if row is None or not self.view.holds(row) or self.view.is_hidden(row.node_id):
            return False
        below = row.editor_rect().bottomLeft().toPoint()
        self.exec_row_menu(row, row.mapToGlobal(below))
        return True

    def pill_toggle(self, ids: Collection[int]) -> tuple[tuple[int, ...], bool]:
        """The lines among ``ids`` (shown rows) and the look that toggles them: plain
        text if the first of them is a pill now, else a pill."""
        lines = tuple(
            i
            for i in ids
            if i in self.page.slots and self.page.slots[i].item.node.type is NodeType.LINE
        )
        first = self.page.slots[lines[0]] if lines else None
        return lines, not (first is not None and first.kind is RowKind.CHIP)

    def pick_cell(self, row: TableRow, point: QPointF) -> None:
        """A right-click on a table cell makes it the cell its row menu acts on. While
        typing in that table the cursor goes there too, at the clicked place."""
        cell = row.cell_at(point)
        if self.view.typing.editing_row is not row or not row.editor_active:
            row.set_cell(*cell)
            return
        if cell == row.cell:
            return
        scrolled = row.scroll_x
        self.view.typing.edit_cell(row.node_id, *cell)
        editor = self.view.typing.editor
        if editor is not None:
            point = point - QPointF(row.scroll_x - scrolled, 0)  # the cell came into view
            editor.set_cursor_at((point - QPointF(editor.pos())).toPoint())

    def cell_menu(self, menu: QMenu) -> None:
        """The cell editor's own menu (cut, copy, paste) gets the table's actions, and Move
        under... and the links to the PDF for the table as a whole."""
        row = self.view.typing.editing_row
        if isinstance(row, TableRow) and self.view.editing:
            self._table_actions(menu, row)
            self._move_action(menu, row)
            self._link_actions(menu, row)
