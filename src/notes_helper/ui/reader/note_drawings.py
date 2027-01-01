"""Graphs (task 8.10), charts (task 9.21) and geometry diagrams (task 9.25) of the open note."""

from __future__ import annotations

from typing import TYPE_CHECKING

from notes_helper.core.chart import Chart, from_table
from notes_helper.core.drawing import DrawingKind, is_chart, kind_of
from notes_helper.core.geometry import Diagram
from notes_helper.core.graph import Graph
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db.repository import SAVE_ERRORS
from notes_helper.ui.chart.popup import ChartPopup
from notes_helper.ui.diagram.popup import DiagramPopup
from notes_helper.ui.graph.popup import GraphPopup
from notes_helper.ui.graph.saved import SaveGraphPopup, suggested_name
from notes_helper.ui.overlay import (
    popup_open,
    show_not_saved,
    show_popup,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart

if TYPE_CHECKING:
    pass


class NoteDrawings(ReaderPart):
    """Opens the pop-up of a drawing, and puts what it gives into the note."""

    def new_graph(self, after_id: int | None = None) -> GraphPopup | None:
        """Graph... (Insert or a row's menu): the graph sketcher, for a new graph after
        row ``after_id``, else after the row in use."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader):
            return None
        row = after_id if after_id is not None else self.reader.page_tools.crop_row()
        popup = GraphPopup(self.reader.repo)

        def insert(graph: object) -> None:
            if self.reader.editor is editor and isinstance(graph, Graph):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, graph.to_json())

        popup.finished_graph.connect(insert)
        show_popup(self.reader, popup)
        return popup

    def edit_graph(self, node_id: int) -> GraphPopup | None:
        """Edit graph... (Enter, a double-click or the menu): the sketcher on the graph of
        row ``node_id``. Update changes the note in one undo step."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if source is None:
            return None
        popup = GraphPopup(self.reader.repo, Graph.from_json(source))

        def update(graph: object) -> None:
            if self.reader.editor is editor and isinstance(graph, Graph):
                editor.edit_graph(node_id, graph.to_json())

        popup.finished_graph.connect(update)
        show_popup(self.reader, popup)
        return popup

    def save_graph_copy(self, node_id: int) -> SaveGraphPopup | None:
        """Save to Saved graphs (a graph's row menu): a copy under a name, apart from the
        note's."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return None
        node = editor.tree[node_id]
        if node.graph is None:
            return None
        source = node.graph
        popup = SaveGraphPopup(node.content.strip() or suggested_name(Graph.from_json(source)))

        def take() -> None:
            try:
                saved = self.reader.repo.add_saved_graph(popup.graph_name, source)
            except SAVE_ERRORS as error:
                show_not_saved(self.reader, error)
                return
            self.reader.edit_status.setText(f"“{saved.name}” is in Saved graphs now.")

        popup.accepted.connect(take)
        show_popup(self.reader, popup)
        return popup

    def insert_graph(self, graph: Graph) -> bool:
        """ "Insert into note" in the Workshop: ``graph`` goes after the row the student
        left, as one undo step, like a crop (``insert_crop``): from PDF only the note comes
        back, and edit mode starts if it is off. The focus ends on the graph."""
        if self.reader.note is None:
            return False
        row = self.reader.page_tools.crop_row()  # before edit mode starts, which moves the focus
        if self.reader.pdf.effective_pdf_mode() is PdfMode.PDF:
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        if self.reader.editor is None and not self.reader.enter_edit_mode():
            return False
        editor = self.reader.editor
        if editor is None:
            return False
        done = editor.insert_graph(row if row in editor.tree else None, graph.to_json())
        current = self.reader.note_view.current_row
        if done and current is not None:
            self.reader.pdf.reveal_on_settle = current.node_id  # the page is only being shown again
        return done

    # Charts (task 9.21)

    def new_chart(self, after_id: int | None = None) -> ChartPopup | None:
        """Chart... (Insert or a row's menu): the chart pop-up, for a new chart after row
        ``after_id``, else after the row in use."""
        if self.reader.editor is None or popup_open(self.reader):
            return None
        return self._insert_from(
            ChartPopup(), after_id if after_id is not None else self.reader.page_tools.crop_row()
        )

    def chart_from_table(self, node_id: int) -> ChartPopup | None:
        """Make chart... (a table's row menu): a new chart after the table, starting from a
        copy of its cells."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return None
        node = editor.tree[node_id]
        if node.type is not NodeType.TABLE:
            return None
        chart, left_out = from_table(Table.from_json(node.content))
        self.reader.page_tools.focus_menu_row(node_id)  # the pop-up gives the focus back to it
        return self._insert_from(ChartPopup(chart, notice=left_out), node_id)

    def _insert_from(self, popup: ChartPopup, row: int | None) -> ChartPopup:
        """Show ``popup``; its chart goes after ``row``, as one undo step."""
        editor = self.reader.editor

        def insert(chart: object) -> None:
            if editor is not None and self.reader.editor is editor and isinstance(chart, Chart):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, chart.to_json())

        popup.finished_chart.connect(insert)
        show_popup(self.reader, popup)
        return popup

    def edit_chart(self, node_id: int) -> ChartPopup | None:
        """Edit chart... (Enter, a double-click or the menu): the pop-up on the chart of row
        ``node_id``. Update changes the note in one undo step."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if not is_chart(source):
            return None
        popup = ChartPopup(Chart.from_json(source or ""), new=False)

        def update(chart: object) -> None:
            if self.reader.editor is editor and isinstance(chart, Chart):
                editor.edit_graph(node_id, chart.to_json())

        popup.finished_chart.connect(update)
        show_popup(self.reader, popup)
        return popup

    # Geometry diagrams (task 9.25)

    def new_diagram(self, after_id: int | None = None) -> DiagramPopup | None:
        """Diagram... (Insert or a row's menu): the diagram pop-up, for a new one after row
        ``after_id``, else after the row in use."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader):
            return None
        row = after_id if after_id is not None else self.reader.page_tools.crop_row()
        popup = DiagramPopup()

        def insert(diagram: object) -> None:
            if self.reader.editor is editor and isinstance(diagram, Diagram):
                at = row if row is not None and row in editor.tree else None
                editor.insert_graph(at, diagram.to_json())

        popup.finished_diagram.connect(insert)
        show_popup(self.reader, popup)
        return popup

    def edit_diagram(self, node_id: int) -> DiagramPopup | None:
        """Edit diagram... (Enter, a double-click or the menu): the pop-up on the diagram of row
        ``node_id``. Update changes the note in one undo step."""
        editor = self.reader.editor
        if editor is None or popup_open(self.reader) or node_id not in editor.tree:
            return None
        source = editor.tree[node_id].graph
        if source is None or kind_of(source) is not DrawingKind.DIAGRAM:
            return None
        popup = DiagramPopup(Diagram.from_json(source))

        def update(diagram: object) -> None:
            if self.reader.editor is editor and isinstance(diagram, Diagram):
                editor.edit_graph(node_id, diagram.to_json())

        popup.finished_diagram.connect(update)
        show_popup(self.reader, popup)
        return popup
