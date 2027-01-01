"""The outline (task 6.3, ``docs/design/Reader — Sidebar outline.svg``): the open note's
chapters and headings fold out in the sidebar under its title (``SidebarOutline``), in
every view mode. Outline in a note's ⋮ menu (or a right-click on the note) turns it on or
off, opening that note first if it is another; Ctrl/Cmd+Shift+O turns it on, opening a
collapsed sidebar, and puts the keyboard in it, or, from inside it, turns it off and hands
the keyboard back to the note. It is the app's, kept in the view settings. It follows the
tree as it is edited, and draws the section at the top of the page in the accent colour.
Clicking an entry, or Enter on it, scrolls the note there (out of focus mode if it hides
it, opening collapsed nodes above it) and puts the focus on its row. In PDF only, an entry
with a ``source_page`` turns the pane to that page instead; one with no page shows
Split, to scroll the note. "Focus on section" (an entry's right-click menu, or
Alt+Right in the outline) puts focus mode on it. Escape in the outline goes back to the note.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    QTimer,
    Slot,
)
from PySide6.QtWidgets import (
    QApplication,
)

from notes_helper.core.hoist import find, path_to
from notes_helper.core.sections import limit_depth, section_at, sections
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart, shown_items
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    shortcut,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

OUTLINE_KEYS: Final = shortcut("outline").keys
IN_VIEW_DELAY_MS: Final = 60  # the section in view follows the scrolling after this pause


class OutlineControl(ReaderPart):
    """Keeps the sidebar's outline as the note is, and goes where it says."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self.in_view_timer = QTimer(self.reader)
        self.in_view_timer.setSingleShot(True)
        self.in_view_timer.setInterval(IN_VIEW_DELAY_MS)
        self.in_view_timer.timeout.connect(self._show_in_view)

    def is_outline_open(self) -> bool:
        """The outline is on (it shows under the open note's title in the sidebar)."""
        return self.reader.state.outline_open()

    def set_outline_open(self, open_: bool) -> None:
        """Turn the outline on or off, for every note after this one too. Turning it off
        with the keyboard in it hands the keyboard back to the note."""
        had_focus = self.outline_has_focus()
        self.reader.state.set_outline_open(open_)
        self.reader.sidebar.set_outline_open(open_)
        self.show_outline_state()
        if not open_ and had_focus:
            self.reader.focus_note()

    @Slot(int)
    def toggle_outline_for(self, note_id: int) -> None:
        """Outline in a note's ⋮ menu: show or hide the outline of the open note; for
        another note, open it with its outline showing. The keyboard stays on the note."""
        if note_id != self.reader.note_id:
            self.reader.note_list.on_sidebar_note(note_id)
            if self.reader.note_id != note_id:
                return
            self.set_outline_open(True)
        else:
            self.set_outline_open(not self.is_outline_open())
        self.reader.focus_note()

    def outline_key(self) -> None:
        """Ctrl/Cmd+Shift+O: turn the outline on, opening a collapsed sidebar, with the
        keyboard in it; from inside it, turn it off (the keyboard goes back to the note)."""
        if popup_open(self.reader) or self.reader.note is None or self.reader.is_empty():
            return
        if self.outline_has_focus():
            self.set_outline_open(False)
            return
        self.reader.sidebar_needed.emit()
        self.reader.sidebar.set_open(True, notify=True)
        self.set_outline_open(True)
        self.reader.outline.focus_list()
        self.reader.sidebar.list_scroll.ensureWidgetVisible(self.reader.outline.tree, 0, 24)

    def outline_has_focus(self) -> bool:
        focus = QApplication.focusWidget()
        outline = self.reader.outline
        return focus is not None and (focus is outline or outline.isAncestorOf(focus))

    def show_outline_state(self) -> None:
        self.reader.outline.set_focus_allowed(self.reader.viewing is None)
        self.show_outline()

    @Slot()
    def show_outline(self) -> None:
        """List the shown tree's chapters and headings (the whole note, in focus mode or
        not). Kept up to date while the sidebar is collapsed, to show as it opens."""
        if not self.is_outline_open() or self.reader.note is None:
            return
        depth = self.reader.prefs.get(store.OUTLINE_DEPTH).headings  # task 6.15
        self.reader.outline.set_sections(limit_depth(sections(self.reader.note_view.forest), depth))
        self.in_view_timer.start()

    @Slot()
    def _show_in_view(self) -> None:
        """The section of the row at the top of the page. Kept while the note is hidden
        (PDF only): there is no page to read it from."""
        if not self.is_outline_open() or not self.reader.note_view.isVisibleTo(self.reader):
            return
        row = self.reader.note_view.row_at_top()
        found = section_at(self.reader.note_view.forest, row.node_id) if row is not None else None
        if found is not None and self.reader.outline.item(found) is None:
            # Deeper than the Outline depth setting lists: its nearest listed section.
            path = path_to(self.reader.note_view.forest, found)
            found = next((n.id for n in reversed(path) if self.reader.outline.item(n.id)), None)
        self.reader.outline.set_in_view(found)

    @Slot(int)
    def go_to_section(self, node_id: int) -> bool:
        """An outline entry clicked (or Enter): scroll the note to it, with the focus on
        its row. In PDF only, an entry with a ``source_page`` turns the pane to that page
        and the note stays hidden; one with none shows Split, to scroll the note."""
        item = find(self.reader.note_view.forest, node_id)
        if item is None or self.reader.note is None:
            return False
        if self.reader.pdf.effective_pdf_mode() is PdfMode.PDF:
            page = item.node.source_page
            if page is not None:
                self.reader.pdf_pane.show_page(page)
                self.reader.outline.set_in_view(node_id)
                return True
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        view = self.reader.note_view
        if view.hoist is not None and not any(n.node.id == node_id for n in shown_items(view)):
            self.reader.focus_mode.hoist(None)  # the hoist hides it: the whole note

        def move() -> bool:
            if not view.reveal(node_id):
                return False
            view.scroll_to_chapter(node_id)
            row = view.row(node_id)
            if row is not None:
                view.focus_row(row)
            return True

        if not view.jump_to(node_id, move):  # smooth, then a glow (task 7.8)
            return False
        self.reader.outline.set_current(node_id)
        self.reader.outline.set_in_view(node_id)
        return True

    @Slot(int)
    def focus_on_section(self, node_id: int) -> bool:
        """Focus on section: hoist an outline entry (task 6.2), the keyboard on its row.
        In PDF only, Split shows the note first."""
        if self.reader.viewing is not None or find(self.reader.note_view.forest, node_id) is None:
            return False
        if self.reader.pdf.effective_pdf_mode() is PdfMode.PDF:
            self.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
        if node_id != self.reader.note_view.hoist and not self.reader.focus_mode.hoist(node_id):
            return False
        row = self.reader.note_view.row(node_id)
        if row is not None:
            self.reader.note_view.focus_row(row)
        return True
