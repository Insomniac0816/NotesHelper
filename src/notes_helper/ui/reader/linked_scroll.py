"""Live linked scrolling in Split (task 8.6): the note and the PDF pane follow each other.

While the link is on (the pane's Link button, Ctrl/Cmd+Shift+L, or Settings > Reader):

- The student turns the pane's page (``PdfPane.page_turned``): the note scrolls to that
  page's first row. Only the scroll moves; the focus and the selection stay.
- The student scrolls the note: the pane turns to the page of the row at its top, read a
  few times a second while the scroll goes on. A smooth jump (a search match, an outline
  entry) counts once, where it ends.

The rules for a page with no rows, a row with no page, collapsed parents and focus mode are
those of a view switch (``view_sync``); the reader supplies them.

No loop: a page the link turned is not followed back (``quiet``), and the row a link's scroll
lands on is the row the note's next scroll is compared with, so arriving there is no scroll
of the student's. The same comparison drops scrolls that nobody made: a note opened and put
back in its place, a pane or window resized (``rebase``).

Paused, neither side moves and nothing is caught up later: the next scroll goes on.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Final

from PySide6.QtCore import QEvent, QObject, QTimer, Slot

from notes_helper.ui import motion
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.pdf_pane import PdfPane

FOLLOW_MS: Final = 50  # how often the pane follows a note being scrolled


class LinkedScroll(QObject):
    """``active``: the link is on and both sides show. ``paused``: typing or dragging.
    ``row_for_page``: the row a page goes to, or None. ``page_for_row``: the page of the
    row with that node id, or None. ``page_with_rows``: the page that stands in for one
    with no rows."""

    def __init__(
        self,
        view: NoteView,
        pane: PdfPane,
        *,
        active: Callable[[], bool],
        paused: Callable[[], bool],
        row_for_page: Callable[[int], NodeRow | None],
        page_for_row: Callable[[int], int | None],
        page_with_rows: Callable[[int], int | None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._view = view
        self._pane = pane
        self._active = active
        self._paused = paused
        self._row_for_page = row_for_page
        self._page_for_row = page_for_row
        self._page_with_rows = page_with_rows
        self._quiet = False
        self._top: int | None = None  # the row at the top when the note was last read
        self._rebase = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(FOLLOW_MS)
        self._timer.timeout.connect(self._follow_note)
        view.verticalScrollBar().valueChanged.connect(self._on_note_scrolled)
        view.installEventFilter(self)
        pane.page_turned.connect(self._follow_pane)

    @contextmanager
    def quiet(self) -> Iterator[None]:
        """A page turned in here is not the student paging: the note stays."""
        before, self._quiet = self._quiet, True
        try:
            yield
        finally:
            self._quiet = before

    def rebase(self) -> None:
        """The note was moved or laid out again by the app: once it has settled, its place
        is the one the next scroll is compared with, and the pane stays."""
        self._rebase = True
        self._timer.start()

    def align(self) -> None:
        """The link was just turned on: the pane goes to the note's page."""
        self._rebase = False
        self._top = self._top_row()
        if self._active() and not self._pane.crop_mode:
            self._turn_pane()

    # The note follows the pane

    @Slot(int)
    def _follow_pane(self, page: int) -> None:
        if self._quiet or not self._active() or self._paused():
            return
        row = self._row_for_page(page)
        if row is None or row is self._view.row_at_top():
            return
        node_id = row.node_id

        def move() -> bool:
            if not self._view.scroll_to(node_id):
                return False
            self._top = self._top_row()  # near the note's end, a row above ``row``
            return True

        self._view.jump_to(node_id, move)

    # The pane follows the note

    @Slot()
    def _on_note_scrolled(self) -> None:
        if self._paused():
            self._rebase = True  # even if the pause ends before the timer does
        if not self._timer.isActive():  # not started again: the pane follows as it goes
            self._timer.start()

    @Slot()
    def _follow_note(self) -> None:
        if motion.is_running(self._view.verticalScrollBar(), "scroll"):
            self._timer.start()  # a smooth jump: only where it ends counts
            return
        top = self._top_row()
        moved = top != self._top and not self._rebase
        self._top, self._rebase = top, False
        if moved and self._active() and not self._paused() and not self._pane.crop_mode:
            self._turn_pane()  # (turning the page would lose a crop box being drawn)

    def _turn_pane(self) -> None:
        page = self._page_for_row(self._top) if self._top is not None else None
        # A page with no rows (or the note's end) already stands beside the right rows.
        if page is None or self._page_with_rows(self._pane.page) == page:
            return
        with self.quiet():
            self._pane.show_page(page)

    def _top_row(self) -> int | None:
        place = self._view.scroll_position()
        return place[0] if place is not None else None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is QEvent.Type.Resize:
            self.rebase()
        return False
