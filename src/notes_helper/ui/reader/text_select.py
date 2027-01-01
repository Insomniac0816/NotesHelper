"""Selecting text with a drag while reading (task 9.28).

A press on a row (or beside it) does what it always did. Moving past the system's drag distance
with the button held starts a selection there, which follows the pointer over any number of rows
and scrolls the page near its top and bottom edges. ``selected`` says that a drag was let go with
text in it; ``cleared`` that the selection went; ``moved`` that it may be somewhere else on the
screen.

The selection is kept by node id and place in the text (``core.text_selection``), so rows scrolled
away, or not made yet (task 9.10), are in it like any other. Anything that draws the page again
ends it. There is none in edit mode, in study mode (a drag must not show an answer) or in an old
version (``allowed``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPointF, QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from notes_helper.core.clipboard import selected_text
from notes_helper.core.model import Node
from notes_helper.core.text_selection import TextPlace, TextSelection, TextSpan, part

if TYPE_CHECKING:
    from notes_helper.ui.reader.node_row import NodeRow
    from notes_helper.ui.reader.note_view import NoteView

SCROLL_MS = 16


class TextSelect(QObject):
    selected = Signal()  # a drag was let go, with text in it
    cleared = Signal()  # there is no selection any more
    moved = Signal()  # the page scrolled or changed size under it

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self._view = view
        self.allowed = True  # False while the reader shows a version
        self.pen: QCursor | None = None  # the pointer while highlighting goes on
        self._selection: TextSelection | None = None
        self._pressed: QPointF | None = None  # where the button went down (global)
        self._anchor: TextPlace | None = None  # set once the press became a drag
        self._pointer = QPointF()  # global
        self._painted: set[int] = set()  # the rows showing a part of it
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(SCROLL_MS)
        self._scroll_timer.timeout.connect(self._scroll)

    # What is selected

    def possible(self) -> bool:
        """Whether text can be selected now."""
        return self.allowed and not self._view.editing and self._view.blanks.study is None

    @property
    def active(self) -> bool:
        """Text is selected, or a drag is selecting it."""
        return self._selection is not None

    @property
    def dragging(self) -> bool:
        return self._anchor is not None

    def parts(self) -> list[tuple[Node, TextSpan]]:
        """The selected text in reading order: each node with the part of it."""
        ends = self._ends()
        if ends is None:
            return []
        nodes = (
            self._view.shown_node(i)
            for i in self._view.shown_between(ends[0].node_id, ends[1].node_id)
        )
        return [
            (node, span)
            for node in nodes
            if node is not None and (span := part(node, *ends)) is not None
        ]

    def spans(self) -> list[TextSpan]:
        return [span for _, span in self.parts()]

    def text(self) -> str:
        return selected_text(self.parts())

    def _ends(self) -> tuple[TextPlace, TextPlace] | None:
        """The first and the last place, in reading order."""
        chosen = self._selection
        return chosen.ordered(self._view.shown_places) if chosen is not None else None

    def end_rect(self) -> QRect | None:
        """Where the selection ends, in the view: a caret after its last character, else (the
        page scrolled as it was dragged up) before its first. None if neither is in view."""
        spans = self.spans()
        if not spans:
            return None
        for node_id, index in (
            (spans[-1].node_id, spans[-1].end),
            (spans[0].node_id, spans[0].start),
        ):
            row = self._view.made_row(node_id)
            if row is None or not self._view.node_in_view(node_id):
                continue
            rect = row.caret_rect(index)
            port = self._view.viewport()
            place = QRect(row.mapTo(port, rect.topLeft().toPoint()), rect.size().toSize())
            if place.bottom() > 0 and place.top() < port.height():
                return place
        return None

    # The mouse (called by the rows, and by the view for a press beside them)

    def press(self, pos: QPointF) -> None:
        self.clear()
        self._pressed = pos if self.possible() else None

    def move(self, pos: QPointF, buttons: Qt.MouseButton) -> bool:
        """True while a press is held."""
        if self._pressed is None:
            return False
        if not buttons & Qt.MouseButton.LeftButton:  # let go where no one told us
            self.cancel()
            return False
        self._pointer = pos
        if self._anchor is None:
            if (pos - self._pressed).manhattanLength() < QApplication.startDragDistance():
                return True
            self._anchor = self._place_at(self._pressed)
            if self._anchor is None:
                self._pressed = None
                return False
            self._scroll_timer.start()
        self._follow()
        return True

    def release(self) -> bool:
        """True if a press was held."""
        held, dragged = self._pressed is not None, self._anchor is not None
        self._pressed = self._anchor = None
        self._scroll_timer.stop()
        if dragged:
            if self.spans():
                self.selected.emit()
            else:  # back to where it started, or only over pictures
                self.clear()
        return held

    def _follow(self) -> None:
        """The selection ends under the pointer."""
        place = self._place_at(self._pointer)
        if self._anchor is None or place is None:
            return
        starts = self._selection is None
        self._selection = TextSelection(self._anchor, place)
        self._paint()
        if starts:
            self._view.repaint_frame()

    def _place_at(self, pos: QPointF) -> TextPlace | None:
        """The place in the text nearest to ``pos`` (global)."""
        point = self._view.viewport().mapFromGlobal(pos)
        row = self._view.row_nearest(round(point.y()))
        if row is None:
            return None
        return TextPlace(row.node_id, row.index_at(row.mapFromGlobal(pos)))

    @Slot()
    def _scroll(self) -> None:
        self._view.drag.scroll_for_drag(self._pointer.toPoint())  # then ``page_moved``

    def page_moved(self) -> None:
        """The page scrolled or changed size."""
        if self._anchor is not None:
            self._follow()
        elif self._selection is not None:
            self.moved.emit()

    # Ending it

    def cancel(self) -> bool:
        """Escape: forget the press or drag, and the selection. False if there was nothing."""
        was = self._anchor is not None or self._selection is not None
        self._pressed = self._anchor = None
        self._scroll_timer.stop()
        self.clear()
        return was

    def clear(self) -> None:
        if self._selection is None:
            return
        self._selection = None
        self._paint()
        self._view.repaint_frame()
        self.cleared.emit()

    # Painting: only the rows whose part changed

    def _paint(self) -> None:
        now: dict[int, tuple[int, int]] = {}
        ends = self._ends()
        if ends is not None:
            for node_id in self._view.shown_between(ends[0].node_id, ends[1].node_id):
                row = self._view.made_row(node_id)
                span = part(row.item.node, *ends) if row is not None else None
                if span is not None:
                    now[node_id] = (span.start, span.end)
        for node_id in self._painted | now.keys():
            row = self._view.made_row(node_id)
            if row is not None:
                row.set_text_part(now.get(node_id))
        self._painted = set(now)

    def paint_row(self, row: NodeRow) -> None:
        """Show on a row made just now its part of the selection."""
        ends, at = self._ends(), self._view.shown_places
        here = at.get(row.node_id)
        if ends is None or here is None or not at[ends[0].node_id] <= here <= at[ends[1].node_id]:
            return
        span = part(row.item.node, *ends)
        if span is not None:
            row.set_text_part((span.start, span.end))
            self._painted.add(row.node_id)

    # The pointer

    def cursor(self, on_text: bool) -> QCursor | None:
        if not self.possible():
            return None
        if self.pen is not None:
            return self.pen
        return QCursor(Qt.CursorShape.IBeamCursor) if on_text else None

    def under_pointer_again(self) -> None:
        """The pointer over the note as it should be now, without waiting for it to move."""
        widget = QApplication.widgetAt(QCursor.pos())
        if widget is not None and self._view.isAncestorOf(widget):
            widget.unsetCursor()
            if self.pen is not None:
                widget.setCursor(self.pen)
