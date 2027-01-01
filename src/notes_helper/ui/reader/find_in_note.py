"""Search (task 3.3) finds text in the open note as it is typed: every match is highlighted,
the count shows in the bar, with a button to the next and the previous match, and the first
match from the top of the page in view becomes the current one. Enter or the down button goes
to the next match, Shift+Enter or the up button to the previous, both wrapping around; going
to a match opens the collapsed nodes above it, and closes again what only the match before
needed. Escape or a blank
search clears the highlights and leaves open what shows the last match. The search stays when
another note opens or the note is read again (after Save), and finds in what is shown.
Ctrl/Cmd+F puts the cursor in the bar (task 8.23). A row found in the search of all notes
opens here with the bar filled in and the focus on the row (``open_at_row``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Qt,
    Slot,
)

from notes_helper.core.hoist import branch_forest
from notes_helper.core.search import (
    Match,
    count_text,
    find_matches,
    match_at_or_after,
    match_before,
    normalise_query,
    reading_order,
    short_count_text,
    step,
)
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart, shown_items
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    HoistSearch,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen


class FindInNote(ReaderPart):
    """The search bar of the reader: its matches, and the way to a row."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._outside = 0  # search matches outside the hoisted branch (task 6.2)

    # Search

    @property
    def query(self) -> str:
        return normalise_query(self.reader.search.text())

    def current_match(self) -> Match | None:
        index = self.reader.note_view.current_match
        return self.reader.note_view.matches[index] if index is not None else None

    @Slot(str)
    def on_search_changed(self, _text: str) -> None:
        """Search again as the query changes. The current match moves on from where it
        was, or starts from the top of the page in view, and comes into view."""
        follow = self.current_match()
        if follow is None:
            top = self.reader.note_view.row_at_top()
            follow = Match(top.node_id, 0, 0) if top is not None else None
        self.find(follow, jump=True)

    def find(self, follow: Match | None, *, jump: bool) -> None:
        """Find the query in the open note. With ``follow``, the current match is the
        first at or after it; with ``jump``, it is also brought into view."""
        shown = branch_forest(self.reader.forest, self.reader.note_view.hoist)
        skip = self.reader.study.studying  # study mode: hidden text is no match (task 6.17)
        matches = find_matches(shown, self.query, skip_hidden=skip) if self.reader.note else []
        # Hoisted, search stays in the branch; the count says what is outside (6.2).
        self._outside = 0
        if shown is not self.reader.forest and self.query:
            everywhere = find_matches(self.reader.forest, self.query, skip_hidden=skip)
            outside = len(everywhere) - len(matches)
            # Search in focus mode: Whole note (task 6.15). Matches outside the branch
            # leave focus mode, and the search goes on in the whole note.
            whole = self.reader.prefs.get(store.HOIST_SEARCH) is HoistSearch.WHOLE
            if whole and outside > 0 and self.reader.focus_mode.hoist(None):
                matches = everywhere
            else:
                self._outside = outside
        if not self.query:
            self.reader.note_view.keep_peek()  # the search ended: what it opened stays open
        current = None
        if matches and follow is not None:
            order = reading_order(self.reader.forest)
            current = match_at_or_after(matches, order, follow.node_id, follow.start)
        self.reader.note_view.set_matches(matches, current)
        if jump and current is not None:
            self.reader.note_view.show_match(current)
        self.show_count()

    def refresh_search(self) -> None:
        """Find again in the note as shown, keeping the current match where it was: for
        edits made on the page (task 4.1)."""
        self.find(self.current_match(), jump=False)

    @Slot()
    def next_match(self) -> None:
        self._step(forward=True)

    @Slot()
    def previous_match(self) -> None:
        self._step(forward=False)

    def _step(self, *, forward: bool) -> None:
        matches = self.reader.note_view.matches
        if not matches or popup_open(self.reader):
            return
        index = self.reader.note_view.current_match
        if index is None:  # none chosen yet: from the top of the page in view
            top = self.reader.note_view.row_at_top()
            node_id = top.node_id if top is not None else matches[0].node_id
            order = reading_order(self.reader.forest)
            pick = match_at_or_after if forward else match_before
            index = pick(matches, order, node_id, 0)
        else:
            index = step(index, len(matches), forward)
        if index is not None:
            chosen = index
            self.reader.note_view.jump_to(  # smooth, then a glow (task 7.8)
                matches[chosen].node_id, lambda: self.reader.note_view.show_match(chosen)
            )
        self.show_count()

    @Slot()
    def focus_search(self) -> None:
        """Ctrl/Cmd+F: the cursor in the search bar, its text selected to type over. In PDF
        only, Split shows the note first, as the bar finds in the note."""
        if self.reader.note is None:
            return
        if not self.reader.pdf.note_shown():
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        self.reader.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.reader.search.selectAll()

    def open_at_row(self, node_id: int, text: str) -> bool:
        """Go to a row of the note just opened (task 8.23): ``text`` in the search bar, its
        match in the row as the current one, what hides the row opened, and the focus on
        it. A row that an unsaved draft deleted: the nearest one the draft still has."""
        target = self.make_way_to(node_id)
        if target is None:
            return False
        view = self.reader.note_view
        self.reader.search.setText(text)
        self.find(Match(target, 0, 0), jump=True)
        row = view.row(target)
        if row is None or not view.reveal(target):
            return False
        view.focus_row(row)
        return True

    def make_way_to(self, node_id: int) -> int | None:
        """Show the note, whole if need be, to go to ``node_id``: the row to go to, or None."""
        if self.reader.note is None:
            return None
        if not self.reader.pdf.note_shown():
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        target = self._nearest_kept(node_id)
        if target is None:
            return None
        view = self.reader.note_view
        if view.hoist is not None and not any(n.node.id == target for n in shown_items(view)):
            self.reader.focus_mode.hoist(None)  # the hoist hides it: the whole note
        # Here, not where the note was left.
        self.reader.open_at_top = self.reader.from_start = self.reader.pending_scroll = False
        return target

    def _nearest_kept(self, node_id: int) -> int | None:
        """``node_id`` if the note shown has it, else the nearest row of the saved note
        that it has: the next one down, else the one above."""
        kept = reading_order(self.reader.forest)
        if node_id in kept or self.reader.note is None:
            return node_id if node_id in kept else None
        saved = list(reading_order(self.reader.repo.load_tree(self.reader.note.id)))
        if node_id not in saved:
            return next(iter(kept), None)
        at = saved.index(node_id)
        around = [*saved[at + 1 :], *reversed(saved[:at])]
        return next((other for other in around if other in kept), next(iter(kept), None))

    def show_count(self) -> None:
        searching = bool(self.query) and self.reader.note is not None
        count = len(self.reader.note_view.matches) if searching else 0
        current = self.reader.note_view.current_match
        full = count_text(count, current) if searching else ""
        short = short_count_text(count, current) if searching else ""
        self.reader.search.set_searching(searching, full, short)
        self.reader.match_count.setToolTip(full)
        self.reader.hoist_bar.set_outside(self._outside if searching else 0)
        for button in (self.reader.previous_button, self.reader.next_button):
            button.setEnabled(count > 0)
