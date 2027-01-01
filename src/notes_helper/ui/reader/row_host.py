"""What a row asks of the view holding it (``node_row``, ``note_view``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget

from notes_helper.core.table import Widths
from notes_helper.ui.reader.row_look import SelectMode

if TYPE_CHECKING:
    from notes_helper.ui.reader.node_row import NodeRow


class RowHost(Protocol):
    """What a row asks of the view holding it."""

    def toggle(self, node_id: int) -> None: ...

    def open_page(self, node_id: int) -> None: ...

    def pages_open(self) -> bool:
        """The note's original has pages to show. Not for slides (task 8.5): their page tags
        only say the slide's number."""

    def move_focus(self, row: NodeRow, step: int) -> None: ...

    def focus_parent(self, row: NodeRow) -> None: ...

    def focus_first_child(self, row: NodeRow) -> None: ...

    def edit_row(self, row: NodeRow, point: QPointF | None) -> None:
        """Edit the row's text in place, with the cursor at ``point`` (row coordinates),
        or at the end of the text for None. Only asked in edit mode."""

    def select_row(self, row: NodeRow, mode: SelectMode) -> None:
        """Edit mode: Ctrl/Cmd+click (``toggle``) or Shift+click (``range``) on a row."""

    def escape_row(self, row: NodeRow) -> bool:
        """Edit mode: Escape on a row (not typing in it). It clears the selection; with
        nothing selected it may take the focus off the rows (see ``NoteView``). False if it
        had nothing to do: the window may have (task 9.26)."""

    def extend_focus(self, row: NodeRow, step: int) -> None:
        """Edit mode: Shift+Up/Down, the keyboard's Shift+click on the next row."""

    def focus_changed(self, row: NodeRow) -> None:
        """The row gained or lost the keyboard focus."""

    def grab_row(self, row: NodeRow) -> None:
        """Edit mode: the drag handle was pressed. Nothing moves yet."""

    def drag_row(self, row: NodeRow, pos: QPointF) -> None:
        """The handle was dragged to ``pos`` (global): show where the drop would go."""

    def drop_row(self, row: NodeRow, pos: QPointF) -> None:
        """The handle was let go at ``pos`` (global): drop there, if the drop is allowed."""

    def cancel_drag(self) -> bool:
        """Escape: stop the drag with no change. False if there was no drag."""

    def blank_clicked(self, row: NodeRow, blank: int) -> None:
        """Study mode: a click on covered blank ``blank`` (an index into the row's)."""

    def blank_peeked(self, row: NodeRow, focus_before: QWidget | None) -> None:
        """Study mode: an eye of ``row`` was pressed to peek at its answer. Give the focus
        back to ``focus_before``, where it was as the pointer got there."""

    def open_equation(self, row: NodeRow) -> None:
        """Edit mode: double-click, Enter or F2 on an equation row (task 7.24): open the
        equation editor on its source."""

    def table_moved(self, row: NodeRow) -> None:
        """A table scrolled sideways, or its columns changed width under the pointer: what
        sits on it (the cell editor) goes along."""
        ...

    def table_released(self, row: NodeRow, widths: Widths | None) -> None:
        """The mouse let go of a table's scroll bar or column border. ``widths``: what its
        columns are now to be, or None for no change. The focus goes back to the text
        being typed in."""
        ...

    def open_graph(self, row: NodeRow) -> None:
        """Edit mode: double-click or Enter on a graph (task 8.10) or a chart (task 9.21):
        open the graph sketcher or the chart pop-up on it."""

    def link_broken(self, target: int) -> bool:
        """Whether the row a link leads to is gone (task 9.9)."""
        ...

    def link_tip(self, target: int) -> str:
        """What the pointer over a link says; "" if links do not work here."""
        ...

    def follow_link(self, row: NodeRow, target: int) -> bool:
        """A link was clicked. False if it leads nowhere."""
        ...

    def edit_wanted(self) -> None:
        """A row was double-clicked while reading, where nothing answers that."""

    def press_text(self, pos: QPointF) -> None:
        """The left button went down at ``pos`` (global), on nothing with a use of its own:
        while reading, a drag from here selects text (task 9.28)."""

    def move_text(self, pos: QPointF, buttons: Qt.MouseButton) -> bool:
        """The pointer moved. True while a press on text is held: it is the selection's."""
        ...

    def release_text(self) -> bool:
        """The left button was let go. True if a press on text was held."""
        ...

    def text_cursor(self, on_text: bool) -> QCursor | None:
        """The pointer over a row where text can be selected: a text cursor on the text, the
        pen everywhere while highlighting goes on. None: the usual one."""

    def text_selected(self) -> bool:
        """Text is selected, or being selected."""
        ...
