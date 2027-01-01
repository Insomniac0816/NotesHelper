"""What a redraw of the page keeps (the focus, the place, the selection), and the slide of rows
that come or go (task 7.8).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QWidget,
)

from notes_helper.core.selection import Selection
from notes_helper.ui import motion
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.page_plan import RowSlot
from notes_helper.ui.reader.view_part import ViewPart

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


@dataclass(frozen=True)
class _Kept:
    """What a redraw keeps: the focus (``_focus_spot``) and whether its row was in
    view, the row at the top and how far past it, the rows shown before, the current row and
    the selection."""

    focus: tuple[int | None, int | None] | None
    in_view: bool
    anchor: tuple[int, int] | None
    shown: list[int]
    current: int | None
    selected: Collection[int]
    selection_anchor: int | None


class Redraw(ViewPart):
    """Takes what a redraw keeps before it, and puts it back after."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self.focus_hint: int | None = None  # where the focus goes if its row went (6.2)

    def _top_in_view(self, node_id: int) -> int | None:
        """The top of the node's row (or of its card, for a block) in the viewport, or
        None if it is not shown."""
        row = self.page.by_id.get(node_id)
        if row is None or node_id in self.page.hidden or not row.isVisible():
            return None
        widget: QWidget = self.page.cards.get(node_id) or row
        return widget.mapTo(self.view.viewport(), QPoint(0, 0)).y()

    def start_rows_slide(
        self, slots: list[RowSlot]
    ) -> tuple[motion.Slide, bool, int | None, int, int] | None:
        """Before ``refresh``: when rows only come or only go (an insert, a delete, an undo
        of either), what their animation needs (task 7.8): the picture before, whether rows
        come, where the first going row starts, the page height and the scroll position."""
        if not motion.slides() or not self.view.isVisible():
            return None
        new_ids = {slot.item.node.id for slot in slots}
        old_ids = set(self.page.slots)
        inserted, deleted = new_ids - old_ids, old_ids - new_ids
        if bool(inserted) == bool(deleted):
            return None
        top: int | None = None
        if deleted:
            tops = [y for i in deleted if (y := self._top_in_view(i)) is not None]
            if not tops or not 0 <= min(tops) < self.view.viewport().height():
                return None
            top = min(tops)
        slide = motion.Slide(
            self.view.viewport(), name="row inserted" if inserted else "row deleted"
        )
        if not slide.armed:
            return None
        height, value = self.page.page_height(), self.view.verticalScrollBar().value()
        return slide, bool(inserted), top, height, value

    def play_rows_slide(
        self, slide: motion.Slide, inserted: bool, top: int | None, height: int, value: int
    ) -> None:
        """After ``refresh``: new rows grow in, deleted ones shrink away. Not if the page
        scrolled meanwhile (the pictures would not line up)."""
        if self.view.verticalScrollBar().value() != value:
            return
        if inserted:
            new = self.page.new_ids
            tops = [y for i in new if (y := self._top_in_view(i)) is not None]
            if not tops:
                return
            top = min(tops)
        if top is not None:
            slide.play(top, self.page.page_height() - height)

    def before_redraw(self) -> _Kept:
        """What a redraw keeps, taken before it: see ``after_redraw``."""
        focus = self._focus_spot()
        anchor = self.view.anchor() if self.page.built else None
        current = self.view.current_row.node_id if self.view.current_row is not None else None
        ids = self.view.selection.ids
        seen = focus is not None and self.view.node_in_view(focus[0])
        return _Kept(focus, seen, anchor, self.page.shown, current, ids, self.view.selection.anchor)

    def after_redraw(self, kept: _Kept, *, stay: bool = False) -> None:
        """After a redraw: the selected nodes still there, the current row, the scroll
        position and the focus, as they were before it. ``stay``: see ``_restore_focus``."""
        selection = Selection()
        selection.restore(kept.selected, kept.selection_anchor)
        selection.retain(self.page.slots)
        if kept.anchor is not None:
            self._scroll_back(kept.anchor, kept.shown)
        self.page.fill_view()
        self.view.selecting = True
        try:
            if kept.current is not None:
                self.view.set_current(self.view.row(kept.current))
        finally:
            self.view.selecting = False
        self.view.set_selection(selection)
        if kept.focus is not None:
            self._restore_focus(kept.focus, kept.shown, stay=stay and not kept.in_view)

    def _scroll_back(self, anchor: tuple[int, int], shown: list[int]) -> None:
        """After a redraw, scroll back to ``anchor`` (the row that was at the top). If that
        row is gone (deleted with a dropped block), the nearest row still shown below it
        takes its place at the top, else the one above: never back to the note's start."""
        node_id, offset = anchor
        if self.view.scroll_to(node_id, offset) or node_id not in shown:
            return
        index = shown.index(node_id)
        for other in shown[index + 1 :]:
            if self.view.scroll_to(other):
                return
        for other in reversed(shown[:index]):
            if self.view.scroll_to(other):
                return

    def _focus_spot(self) -> tuple[int | None, int | None] | None:
        """Where the window's focus is on the page: (node id, cursor position) while its
        text is being edited, (node id, None) on a row, (None, None) on the page itself.
        None when the focus is elsewhere (search box, PDF pane, a pop-up's owner)."""
        window = self.view.window()
        focused = window.focusWidget() if window is not None else None
        if focused is None or not (focused is self.view or self.view.isAncestorOf(focused)):
            return None
        editor, row = self.view.typing.editor, self.view.typing.editing_row
        if editor is not None and row is not None and focused is editor:
            return row.node_id, editor.position
        widget: QWidget | None = focused
        while widget is not None and widget is not self.view:
            if isinstance(widget, NodeRow):
                return widget.node_id, None
            widget = widget.parentWidget()
        return None, None

    def _restore_focus(
        self, spot: tuple[int | None, int | None], shown: list[int], *, stay: bool
    ) -> None:
        """Put the focus back after a redraw: the same editor place or row. With ``stay`` (its
        row was out of view) the page does not scroll to it: a row in view takes the focus. A
        row that is gone (deleted) hands it to the nearest row that was shown below it, else
        above it. The selection the redraw kept stays as it is: a neighbour taking the focus is not
        selected, so a second Delete never hits a row the student did not pick."""
        node_id, position = spot
        self.view.selecting = True
        try:
            if node_id is not None and (row := self.view.row(node_id)) is not None:
                if stay or position is None or not self.view.typing.edit(node_id, position):
                    self.view.focus_in_view(None if stay else node_id)
                return
            if node_id is not None and node_id in shown:
                index = shown.index(node_id)
                for other in [*shown[index + 1 :], *reversed(shown[:index])]:
                    if other in self.page.shown_at and (row := self.view.row(other)) is not None:
                        self.view.focus_row(row)
                        return
            # Nothing near survived (a hoisted branch went with its rows): the row that
            # took its place, else one in view, so the page stays where it is (task 9.27).
            # Never nowhere: the keyboard carries on without a click.
            hint, self.focus_hint = self.focus_hint, None
            row = self.view.row(hint) if hint is not None else None
            if row is None or hint in self.page.hidden:
                self.view.focus_in_view()
            else:
                self.view.focus_row(row)
        finally:
            self.view.selecting = False
