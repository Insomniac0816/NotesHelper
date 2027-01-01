"""Dragging (tasks 4.5 and 6.7): a row's drag handle drags the row, or the whole selection if
the row is selected. The top half of a row is the gap above it, the bottom half the gap
below, so there is no dead zone; the dragged rows are skipped. In a gap the nodes can land
at any level ``core.toolbar.drop_levels`` lists, from the next row's to a child of the row
above: each indent step the pointer moves sideways from where the drag started is one
level, starting at the dragged node's own. A full-width accent line with a dot at its start
(``DropIndicator``) shows the place, starting where the nodes will, and a soft tint marks the
row they would go under (``ParentMark``; none at the top level). A gap opens there (rows
slide apart, task 7.8), positions are read as if it were closed so it never moves the place
under the pointer, and a faint ghost of the row follows the pointer (``DragGhost``); the
dropped row settles into its place. Where
``drop_host`` refuses the drop (where the nodes already are, say), no line shows and the
cursor says no. Near the top or bottom edge the page scrolls. Letting go asks ``drop_host``
to move the nodes (one undo step); Escape, or anything that redraws the page, cancels with
no change.
"""

from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Slot
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.core import design_scale
from notes_helper.core.toolbar import (
    DropLevel,
    DropPlace,
)
from notes_helper.ui import motion
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.page_rows import Card
from notes_helper.ui.reader.row_look import (
    CALLOUT_INSET,
    CALLOUT_SPACE,
    INDENT_STEP,
    RowKind,
)
from notes_helper.ui.reader.view_part import ViewPart
from notes_helper.ui.theme import current_tokens

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView

DRAG_EDGE: Final = 48  # px from the top or bottom of the page where a drag scrolls it
DRAG_SCROLL_MAX: Final = 24  # px per tick with the pointer at (or past) the edge
DRAG_SCROLL_MS: Final = 16
DROP_LINE_WIDTH: Final = 2.0
DROP_DOT: Final = 3.0  # radius of the dot at the start of the drop line
GAP_MAX: Final = 96  # px: the gap opened for the dragged rows is their height, up to this
GHOST_MAX: Final = 160  # px: the ghost of a taller row is cut off here
GHOST_OPACITY: Final = 0.55
PARENT_MARK_ALPHA: Final = 40  # of 255: the tint on the row the drop goes under


def drag_scroll_step(y: int, height: int) -> int:
    """How far to scroll the page per tick while dragging at ``y`` (page coordinates in
    view, 0 at the top): up (negative) near the top, down near the bottom, faster closer
    to the edge or past it; 0 elsewhere."""
    edge = min(DRAG_EDGE, height // 4)
    if edge <= 0:
        return 0
    if y < edge:
        return -math.ceil(DRAG_SCROLL_MAX * min((edge - y) / edge, 1.0))
    if y > height - edge:
        return math.ceil(DRAG_SCROLL_MAX * min((y - (height - edge)) / edge, 1.0))
    return 0


class DropHost(Protocol):
    """What the view asks of the note being edited while a row is dragged."""

    def can_drop(self, ids: Collection[int], target_id: int, place: DropPlace) -> bool: ...

    def drop(self, ids: Collection[int], target_id: int, place: DropPlace) -> bool: ...

    def drop_levels(
        self, above: int | None, below: int | None, hoist: int | None
    ) -> list[DropLevel]: ...

    def depth_of(self, node_id: int) -> int: ...


@dataclass(frozen=True)
class DropTarget:
    """Where the dragged nodes would land, and whether the drop host allows it."""

    node_id: int
    place: DropPlace
    allowed: bool
    depth: int = 0  # the nesting depth the nodes would get (0: top level)


class DropIndicator(QWidget):
    """Over the page while dragging: an accent line, with a dot at its start, where the
    nodes would go. Its left end is the indent they would land at."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    @staticmethod
    def pad() -> int:
        return math.ceil(DROP_DOT + DROP_LINE_WIDTH)

    def line_left(self) -> int:
        """Where the line starts (the dot's centre), in the parent's coordinates."""
        return self.x() + self.pad()

    def line_y(self) -> int:
        return self.y() + self.height() // 2

    def show_line(self, left: int, right: int, y: int) -> None:
        pad = self.pad()
        self.setGeometry(QRect(left - pad, y - pad, max(right - left, 0) + 2 * pad, 2 * pad))
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        accent = QColor(current_tokens().accent)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pad = self.pad()
            y = self.height() / 2
            pen = QPen(accent, DROP_LINE_WIDTH)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(pad + DROP_DOT, y), QPointF(self.width() - pad, y))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(pad, y), DROP_DOT, DROP_DOT)
        finally:
            painter.end()


class DragGhost(QWidget):
    """Over the page while dragging: a faint picture of the grabbed row that follows the
    pointer, with the number of nodes when a selection is dragged."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._picture = QPixmap()
        self._count = 0
        self.hide()

    @property
    def count(self) -> int:
        return self._count

    def start(self, row: QWidget, count: int) -> None:
        height = min(row.height(), GHOST_MAX)
        self._picture = row.grab(QRect(0, 0, row.width(), height))
        self._count = count
        self.resize(row.width(), height)

    def follow(self, top_left: QPoint) -> None:
        self.move(top_left)
        if self.isHidden():
            self.show()
        self.raise_()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setOpacity(GHOST_OPACITY)
            painter.drawPixmap(0, 0, self._picture)
            if self._count > 1:
                painter.setOpacity(1.0)
                text = str(self._count)
                metrics = painter.fontMetrics()
                width = max(metrics.horizontalAdvance(text) + 12, 20)
                badge = QRectF(self.width() - width - 6, 4, width, 20)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tokens.accent))
                painter.drawRoundedRect(badge, design_scale.pill(20), design_scale.pill(20))
                painter.setPen(QColor(tokens.on_accent))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
        finally:
            painter.end()


class ParentMark(QWidget):
    """Over the page while dragging: a soft accent tint round the row the dragged nodes
    would go under, so a drop as its child and a drop beside it look different. Hidden
    for a drop at the top level."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.node_id: int | None = None
        self.hide()

    def mark(self, node_id: int, rect: QRect) -> None:
        self.node_id = node_id
        self.setGeometry(rect.adjusted(-2, -2, 2, 2))
        self.show()
        self.update()

    def clear(self) -> None:
        self.node_id = None
        self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:
        accent = QColor(current_tokens().accent)
        fill = QColor(accent)
        fill.setAlpha(PARENT_MARK_ALPHA)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(accent, 1.0))
            painter.setBrush(fill)
            corner = design_scale.SMALL
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner
            )
        finally:
            painter.end()


class RowDrag(ViewPart):
    """One drag of a row or of the selection, from its handle to where it is let go."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self.drag_source: NodeRow | None = None  # the row whose handle is being dragged
        self._drag_ids: tuple[int, ...] = ()
        self._drag_pos = QPoint()  # the pointer, global
        self._drop: DropTarget | None = None
        self._moving: set[int] = set()  # the dragged nodes and their descendants
        self._grab_offset = QPoint()  # the pointer from the grabbed row's top left
        self._grab_x = 0  # the pointer's x (viewport) when the drag started
        self._grab_depth = 0  # the grabbed node's depth
        self._gap: tuple[int | None, int | None] | None = None  # (row above, row below)
        self._spacer: QWidget | None = None  # opens the gap at the drop place
        self._indicator = DropIndicator(self.view.viewport())
        self._parent_mark = ParentMark(self.view.viewport())
        self._ghost = DragGhost(self.view.viewport())
        self._drag_timer = QTimer(self.view)
        self._drag_timer.setInterval(DRAG_SCROLL_MS)
        self._drag_timer.timeout.connect(self._drag_scroll)

    @property
    def dragging(self) -> bool:
        return self.drag_source is not None

    @property
    def drag_ids(self) -> tuple[int, ...]:
        """The nodes being dragged, in reading order."""
        return self._drag_ids

    @property
    def drop_target(self) -> DropTarget | None:
        """Where letting go now would drop, or None (no place under the pointer)."""
        return self._drop

    @property
    def drop_indicator(self) -> DropIndicator:
        return self._indicator

    @property
    def drag_ghost(self) -> DragGhost:
        return self._ghost

    @property
    def parent_mark(self) -> ParentMark:
        """The tint on the row a drop would go under."""
        return self._parent_mark

    @property
    def drop_gap(self) -> QWidget | None:
        """The space opened where the dragged rows would land (None: no gap open)."""
        return self._spacer

    def grab_row(self, row: NodeRow) -> None:
        """RowHost: the handle was pressed. Text editing stops; a row not in the selection
        becomes the selection, and a selected row keeps the whole selection to drag."""
        if not self.view.editing:
            return
        self.view.typing.release_editor()
        self.view.focus_row(row)

    def drag_row(self, row: NodeRow, pos: QPointF) -> None:
        """RowHost: the first call starts the drag, carrying the selection if the row is
        in it, else the row alone."""
        if self.drag_source is None:
            if not self.view.editing or self.view.drop_host is None or not self.view.holds(row):
                row.end_drag()
                return
            self.drag_source = row
            selected = row.node_id in self.view.selection
            self._drag_ids = self.view.selected_ids if selected else (row.node_id,)
            dragged = set(self._drag_ids)
            self._moving = {
                i for i in self.page.slots if i in dragged or self.page.ancestors(i) & dragged
            }
            viewport = self.view.viewport()
            point = viewport.mapFromGlobal(pos.toPoint())
            origin = row.mapTo(viewport, QPoint(0, 0))
            self._grab_offset = point - origin
            self._grab_x = point.x()
            self._grab_depth = self.view.drop_host.depth_of(row.node_id)
            self._ghost.start(row, len(self._drag_ids))
            self._drag_timer.start()
        elif row is not self.drag_source:
            return
        self._drag_pos = pos.toPoint()
        self.update_drop()

    def drop_row(self, row: NodeRow, pos: QPointF) -> None:
        """RowHost: let go. An allowed drop moves the nodes, as one undo step; anything
        else changes nothing."""
        if row is not self.drag_source:
            return
        self._drag_pos = pos.toPoint()
        self.update_drop()
        drop, ids, host = self._drop, self._drag_ids, self.view.drop_host
        ghost = self._ghost.geometry() if self._ghost.isVisible() else None
        self.end_drag()
        if drop is None or not drop.allowed or host is None:
            return
        moved = host.drop(ids, drop.node_id, drop.place)
        if moved and ghost is not None and ids:
            self._settle_drop(ids[0], ghost.topLeft())

    def _settle_drop(self, node_id: int, start: QPoint) -> None:
        """The dropped row glides from where the ghost was let go into its place (Full
        only, task 7.8). The row is there from the start; only a picture of it moves."""
        row = self.page.by_id.get(node_id)
        if row is None or node_id in self.page.hidden or not row.isVisible():
            return
        end = row.mapTo(self.view.viewport(), QPoint(0, 0))
        if not self.view.viewport().rect().intersects(QRect(end, row.size())):
            return
        motion.settle(self.view.viewport(), row, start, end)

    def cancel_drag(self) -> bool:
        """RowHost: Escape stops the drag with no change."""
        if self.drag_source is None:
            return False
        self.end_drag()
        return True

    def end_drag(self) -> None:
        source = self.drag_source
        self.drag_source, self._drag_ids, self._drop = None, (), None
        self._moving = set()
        self._drag_timer.stop()
        self._indicator.hide()
        self._parent_mark.clear()
        self._ghost.hide()
        self._open_gap(None)
        if source is not None:
            source.end_drag()

    def update_drop(self) -> None:
        source, host = self.drag_source, self.view.drop_host
        if source is None:
            return
        viewport = self.view.viewport()
        point = viewport.mapFromGlobal(self._drag_pos)
        self._ghost.follow(point - self._grab_offset)
        gap = self._gap_at(point) if 0 <= point.x() < viewport.width() else None
        if gap != self._gap:
            self._open_gap(gap)
        self._drop, left = None, 0
        if gap is not None and host is not None:
            levels = host.drop_levels(*gap, self.view.hoist)
            lefts = self._level_lefts(levels)
            if lefts:
                # Each indent step sideways from where the drag started is one level,
                # from the grabbed node's own.
                aim = self._grab_depth + (point.x() - self._grab_x) / INDENT_STEP
                level, left = min(lefts, key=lambda pair: abs(pair[0].depth - aim))
                allowed = host.can_drop(self._drag_ids, level.target_id, level.place)
                self._drop = DropTarget(level.target_id, level.place, allowed, level.depth)
        self._show_drop(left)
        source.set_drag_cursor(self._drop is not None and self._drop.allowed)

    def _spacer_span(self) -> tuple[int, int] | None:
        """The open gap's top and bottom in viewport coordinates."""
        spacer = self._spacer
        if spacer is None or not spacer.isVisible():
            return None
        top = spacer.mapTo(self.view.viewport(), QPoint(0, 0)).y()
        return top, top + spacer.height()

    def _gap_at(self, point: QPoint) -> tuple[int | None, int | None] | None:
        """The rows above and below the gap a drop at ``point`` (viewport coordinates)
        goes into: the top half of a row is the gap above it, the bottom half the gap
        below, so there is no dead zone. Dragged rows are skipped. Positions are taken
        as if no gap were open, so opening it never moves the place under the pointer;
        over the open gap the place stays."""
        viewport = self.view.viewport()
        span = self._spacer_span()
        y = min(max(point.y(), 0), viewport.height() - 1)
        shift = 0
        if span is not None:
            if span[0] <= y < span[1]:
                return self._gap
            shift = span[1] - span[0]
            if y >= span[1]:
                y -= shift
        self.page.fill_view()  # the rows in view are all made: the pointer is over one of them
        rows = self.page.made_shown()
        if not rows:
            return None
        index = self.page.shown_at[rows[-1].node_id] + 1
        for row in rows:
            top = row.mapTo(viewport, QPoint(0, 0)).y()
            if span is not None and top >= span[0]:
                top -= shift
            if y < top + row.height() / 2:
                index = self.page.shown_at[row.node_id]
                break
        moving, shown = self._moving, self.page.shown
        above = next((i for i in reversed(shown[:index]) if i not in moving), None)
        below = next((i for i in shown[index:] if i not in moving), None)
        if above is None and below is None:
            return None
        return above, below

    def _between(self, gap: tuple[int | None, int | None]) -> list[int]:
        """The rows shown strictly between the gap's two rows (dragged rows only)."""
        above, below = gap
        start = self.page.shown_at[above] + 1 if above in self.page.shown_at else 0
        end = self.page.shown_at[below] if below in self.page.shown_at else len(self.page.shown)
        return self.page.shown[start:end]

    def _open_gap(self, gap: tuple[int | None, int | None] | None) -> None:
        """Move the open space to ``gap`` (None: close it). No space opens where the
        dragged rows already are: they show the place themselves. On Full the rows slide
        apart to open it, and together where it was (task 7.8); closing it at the end of
        a drag is instant."""
        motion.finish(self.view, "gap")
        self._gap = gap
        old, self._spacer = self._spacer, None
        if old is not None and not isValid(old):
            old = None
        slide = gap is not None and old is not None and motion.slides()
        if old is not None and not slide:
            _remove_spacer(old)
            old = None
        source = self.drag_source
        if gap is not None and source is not None and not self._between(gap):
            above, below = gap
            anchor: QWidget
            if below is not None:
                row, after = self.view.row(below), False
                assert row is not None
                card = row.parentWidget()
                anchor = card if isinstance(card, Card) and self._is_card_title(row) else row
            else:
                assert above is not None
                row, after = self.view.row(above), True
                assert row is not None
                card = row.parentWidget()
                anchor = card if isinstance(card, Card) else row
            parent = anchor.parentWidget()
            layout = parent.layout() if parent is not None else None
            if isinstance(layout, QVBoxLayout) and parent is not None:
                spacer = QWidget(parent)
                spacer.setObjectName("dropGap")
                spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                spacer.setFixedHeight(min(source.height(), GAP_MAX))
                layout.insertWidget(layout.indexOf(anchor) + int(after), spacer)
                spacer.show()  # a layout shows a new child only later
                self._spacer = spacer
        new = self._spacer
        if new is not None and motion.slides():
            self._slide_gap(old, new)
        elif old is not None:
            self._slide_gap(old, None)
        if old is not None or new is not None:
            self.page.settle()

    def _slide_gap(self, old: QWidget | None, new: QWidget | None) -> None:
        """The old gap closes as the new one opens (Full only)."""
        old_height = old.height() if old is not None else 0
        new_height = new.height() if new is not None else 0
        if new is not None:
            new.setFixedHeight(0)

        def step(t: float) -> None:
            if old is not None and isValid(old):
                old.setFixedHeight(round(old_height * (1 - t)))
            if new is not None and isValid(new):
                new.setFixedHeight(round(new_height * t))
            self.page.settle()

        def done() -> None:
            if old is not None and isValid(old):
                _remove_spacer(old)
                self.page.settle()

        motion.tween(self.view, motion.SHORT_MS, step, done, key="gap", name="drag gap")

    def _level_lefts(self, levels: list[DropLevel]) -> list[tuple[DropLevel, int]]:
        """Each level with the x (viewport) its line starts at: where the outline of a row
        at that level starts, so the line shows where the row will land. In a card a
        block's own lines line up with its title, so a new block beside it would start at
        the same x as a line inside it: then the shallower level starts half an indent
        step further left, out of the card, and every level's line is told apart."""
        viewport = self.view.viewport()
        pairs: list[tuple[DropLevel, int]] = []
        for level in reversed(levels):  # deepest first
            row = self.view.row(level.target_id)
            if row is None:
                continue
            left = row.mapTo(viewport, QPoint(0, 0)).x() + round(row.outline_rect().left())
            box = row.callout
            if level.place is DropPlace.INSIDE:
                # A line's children are a step further in, also when it opens a card.
                if not self._is_card_title(row) or row.kind is RowKind.LINE:
                    left += INDENT_STEP
            elif box is not None and box.root_id == row.node_id:
                # Beside the callout: out of its box.
                left -= CALLOUT_SPACE + (CALLOUT_INSET if box.left is not None else 0)
            if pairs:
                left = min(left, pairs[-1][1] - INDENT_STEP // 2)
            pairs.append((level, left))
        return pairs[::-1]

    def _mark_parent(self, drop: DropTarget) -> None:
        """Tint the row the drop goes under: the target itself for a child, else the
        target's parent; nothing at the top level."""
        if drop.place is DropPlace.INSIDE:
            parent_id: int | None = drop.node_id
        else:
            parent_id = self.page.parent_id(drop.node_id)
        row = self.view.row(parent_id) if parent_id is not None else None
        if parent_id is None or row is None or not row.isVisible():
            self._parent_mark.clear()
            return
        origin = row.mapTo(self.view.viewport(), QPoint(0, 0))
        self._parent_mark.mark(parent_id, row.outline_rect().translated(QPointF(origin)).toRect())
        self._indicator.raise_()

    def _is_card_title(self, row: NodeRow) -> bool:
        return self.page.slots[row.node_id].card == row.node_id

    def _show_drop(self, left: int) -> None:
        drop, indicator, gap = self._drop, self._indicator, self._gap
        if drop is None or not drop.allowed or gap is None:
            indicator.hide()
            self._parent_mark.clear()
            return
        self._mark_parent(drop)
        viewport = self.view.viewport()
        span = self._spacer_span()
        if span is not None:
            y = (span[0] + span[1]) // 2
        else:
            between = self._between(gap)
            above, below = gap
            first = between[0] if between else below
            place = first if first is not None else above
            row = self.view.row(place) if place is not None else None
            assert row is not None
            down = 0 if first is not None else row.height()
            y = row.mapTo(viewport, QPoint(0, down)).y()
        row = self.view.row(drop.node_id)
        assert row is not None
        origin = row.mapTo(viewport, QPoint(0, 0))
        right = origin.x() + round(row.outline_rect().right())
        indicator.show_line(left, max(right, left + 40), y)

    @Slot()
    def _drag_scroll(self) -> None:
        if self.drag_source is None:
            return
        self.scroll_for_drag(self._drag_pos)  # the drop target follows in _on_scrolled

    def scroll_for_drag(self, pos: QPoint) -> None:
        """One step of scrolling if ``pos`` (global) is near the top or bottom edge."""
        y = self.view.viewport().mapFromGlobal(pos).y()
        step = drag_scroll_step(y, self.view.viewport().height())
        if step:
            bar = self.view.verticalScrollBar()
            bar.setValue(bar.value() + step)


def _remove_spacer(spacer: QWidget) -> None:
    """Take a drag gap's spacer out of its layout and delete it."""
    parent = spacer.parentWidget()
    layout = parent.layout() if parent is not None else None
    if layout is not None:
        layout.removeWidget(spacer)
    spacer.hide()
    spacer.deleteLater()
