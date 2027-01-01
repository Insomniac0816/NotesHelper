"""The original PDF (task 5.8, ``docs/design/Reader — Split.svg`` and ``Reader — PDF
only.svg``): three buttons in the header choose Notes
only, Split (the note on the left, the PDF pane on the right, a divider between) or PDF
only (the pane across the reader, the sidebar kept); Ctrl/Cmd+\\ steps through them. The
mode is the app's, kept in the view settings with the divider; a note with no PDF shows
Notes only, and the mode comes back on the next note that has one. A blank note hides the
buttons; a kept PDF that is missing or cannot be read disables them, saying why.

The modes only show or hide the note's side, so the note keeps its place, selection,
collapse state and edit session. In PDF only, search, Collapse/Expand all and Edit wait
for the note to show again (Ctrl/Cmd+S still saves). Clicking a note in the sidebar there
shows its first ``source_page``. While the pane shows, a page tag shows its page in the
pane rather than the pop-up. Tab moves between the note and the pane; keys pressed in the
pane never change the note. In edit mode a row's menu links it to a page of the PDF by hand
(``link_page``, task 8.16), changes the page or unlinks it.

Linked scrolling (task 8.6, ``linked_scroll``): in Split, the pane's Link button,
Ctrl/Cmd+Shift+L or the switch in Settings (one saved value, off at first) makes the note
and the pane follow each other. It waits while a row is being typed in or dragged. A page
turned from the note (a page tag, Go to selected) leaves the note where it is.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    QPoint,
    Qt,
    QTimer,
    QUrl,
    Slot,
)
from PySide6.QtWidgets import (
    QApplication,
    QToolTip,
)

from notes_helper.core.model import Note, TreeNode
from notes_helper.core.source_file import is_pdf
from notes_helper.importer.pipeline import library_path
from notes_helper.ui.overlay import (
    popup_open,
    show_popup,
)
from notes_helper.ui.page_view import PageImages
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.page_preview import PDF_MISSING_MESSAGE, PagePreviewPopup
from notes_helper.ui.reader.pdf_copy import make_copy
from notes_helper.ui.reader.pdf_pages import Load, PdfPages
from notes_helper.ui.reader.pdf_pane import (
    GO_TO_SELECTED_TIP,
    NO_SOURCE_PAGE_TIP,
)
from notes_helper.ui.reader.pdf_place import PdfMode, PdfPlace, clamp_share, next_mode
from notes_helper.ui.reader.reader_part import ReaderPart, shown_items
from notes_helper.ui.reader.view_sync import (
    first_node_on,
    nearest_page,
    page_near_row,
    shown_node,
)
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    set_tip,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

MODE_BUTTONS: Final = (
    (PdfMode.NOTES, "view_notes", "Notes only"),
    (PdfMode.SPLIT, "view_split", "Split: the note and its PDF side by side"),
    (PdfMode.PDF, "view_pdf", "PDF only"),
)
PDF_UNREADABLE_MESSAGE: Final = (
    "The original PDF can't be read, so its pages can't be shown. The note itself is safe."
)
COPY_FAILED_MESSAGE: Final = "The PDF could not be copied for the PDF viewer."
ORIGINAL_MISSING_MESSAGE: Final = (
    "The original file is missing from the data folder. The note itself is safe."
)
ORIGINAL_COPY_FAILED_MESSAGE: Final = "The original file could not be copied to open it."
NO_PROGRAM_MESSAGE: Final = "No program on this computer opens {ending} files."


def first_source_page(forest: list[TreeNode]) -> int | None:
    """The first page of the PDF a note's nodes came from, or None (a blank note)."""
    pages = [
        item.node.source_page
        for root in forest
        for item in root.walk()
        if item.node.source_page is not None
    ]
    return min(pages) if pages else None


class PdfSide(ReaderPart):
    """The note's original beside it: what shows, and how the two sides keep together."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._pages: PageImages | None = None
        self._pdf_pages = PdfPages(self.reader)  # the open note's PDF, drawn on a worker (5.8)
        self._pdf_mode = self.reader.state.pdf_mode()
        self._hidden_anchor: tuple[int, int] | None = None  # the note's place, in PDF only
        self.reveal_on_settle: int | None = None  # a crop's row, shown once the note settles
        # Each side's place when it was hidden, to see whether the other side moved (6.12)
        self._hidden_page: int | None = None  # the pane's page when the note hid
        self._pane_hidden_at: tuple[int, int] | None = None  # the note's place when the pane hid

    # Page preview

    @Slot(int)
    def open_page(self, node_id: int) -> PagePreviewPopup | None:
        """Preview the page of the original PDF that ``node_id`` came from."""
        note = self.reader.note
        row = self.reader.note_view.row(node_id)
        if note is None or row is None or row.page is None or popup_open(self.reader):
            return None
        if self.can_open_original():  # its slides have no pictures
            return None
        if self.pdf_pane_shown():  # the pane shows it, beside the note
            with self.reader.linked_scroll.quiet():  # the note stays on the row clicked
                self.reader.pdf_pane.show_page(row.page)
            return None
        pdf = self.pdf_path()
        if self._pages is None:
            self._pages = PageImages(pdf)
        image = self._pages.image(row.page)
        missing = pdf is not None and not pdf.is_file()  # deleted from the data folder
        popup = PagePreviewPopup(
            row.page,
            note.title,
            image,
            self._pages.scale,
            message=PDF_MISSING_MESSAGE if missing else None,
        )
        show_popup(self.reader, popup)
        return popup

    def close_pages(self) -> None:
        if self._pages is not None:
            self._pages.close()
            self._pages = None

    # The original PDF (task 5.8)

    @property
    def pdf_pages(self) -> PdfPages:
        return self._pdf_pages

    def original_path(self) -> Path | None:
        """The open note's kept original (a PDF, PowerPoint or Word file), or None (no note,
        or a blank note)."""
        note = self.reader.note
        if note is None or not note.source_file:
            return None
        return library_path(self.reader.library_dir, note.source_file)

    def pdf_path(self) -> Path | None:
        """The original if it is a PDF, else None: everything about pages (the pane, the view
        buttons, the crop tool, page links and previews) is only for a note that has one."""
        path = self.original_path()
        return path if path is not None and is_pdf(path) else None

    def can_open_original(self) -> bool:
        """The note is from a PowerPoint or Word file, which only its own program shows."""
        return self.original_path() is not None and self.pdf_path() is None

    def pdf_problem(self) -> str | None:
        """Why the open note's PDF cannot be shown, or None if it can (or it has none)."""
        path = self.pdf_path()
        if path is None or self._pdf_pages.load is not Load.FAILED:
            return None
        return PDF_MISSING_MESSAGE if not path.is_file() else PDF_UNREADABLE_MESSAGE

    def pdf_usable(self) -> bool:
        return self.pdf_path() is not None and self._pdf_pages.load is not Load.FAILED

    @property
    def pdf_mode(self) -> PdfMode:
        """The mode chosen for every note with a PDF."""
        return self._pdf_mode

    def effective_pdf_mode(self) -> PdfMode:
        """The mode shown: Notes only for a note whose PDF cannot be shown."""
        return self._pdf_mode if self.pdf_usable() else PdfMode.NOTES

    def pdf_pane_shown(self) -> bool:
        return self.effective_pdf_mode() is not PdfMode.NOTES

    def note_shown(self) -> bool:
        return self.effective_pdf_mode() is not PdfMode.PDF

    def set_pdf_mode(self, mode: PdfMode) -> bool:
        """Show the open note in ``mode``, and every note with a PDF after it. False if
        the open note's PDF cannot be shown (the buttons say why)."""
        if not self.pdf_usable():
            self.apply_pdf_mode()
            problem = self.pdf_problem()
            if problem is not None and self.reader.isVisible():
                QToolTip.showText(
                    self.reader.view_modes.mapToGlobal(
                        QPoint(0, self.reader.view_modes.height() + 4)
                    ),
                    problem,
                    self.reader.view_modes,
                )
            return False
        if mode is not self._pdf_mode:
            self._pdf_mode = mode
            self.reader.state.set_pdf_mode(mode)
        self.apply_pdf_mode()
        return True

    @Slot()
    def cycle_pdf_mode(self) -> bool:
        """Ctrl/Cmd+\\: Notes only, Split, PDF only, and round again."""
        if self.pdf_path() is None:
            return False
        return self.set_pdf_mode(next_mode(self._pdf_mode))

    def apply_pdf_mode(self) -> None:
        """Show the note, the pane or both, as the effective mode says. The note is only
        hidden, never rebuilt: its place, selection and edit session stay."""
        mode = self.effective_pdf_mode()
        show_note, show_pdf = mode is not PdfMode.PDF, mode is not PdfMode.NOTES
        focus = QApplication.focusWidget()
        focus_in_note = focus is not None and self.reader.note_panel.isAncestorOf(focus)
        focus_in_pane = self.reader.pdf_pane.has_focus_inside()
        note_was_shown = self.reader.note_panel.isVisibleTo(self.reader)
        pane_was_shown = self.reader.pdf_pane.isVisibleTo(self.reader)
        anchor = None
        if note_was_shown and self.reader.note is not None and not self.reader.pending_scroll:
            anchor = self.reader.note_view.scroll_position()
        if anchor is not None and not show_note:
            self._hidden_anchor = anchor
        sync = self._can_sync_views()
        if show_pdf and not pane_was_shown:
            moved = anchor is not None and self._pane_hidden_at not in (None, anchor)
            self._pane_hidden_at = None
            if sync and moved and anchor is not None:
                self._turn_pane_to_row(anchor[0])
        elif pane_was_shown and not show_pdf:
            self._pane_hidden_at = anchor  # from PDF only, set once the note has settled
        if note_was_shown and not show_note:
            self._hidden_page = self.reader.pdf_pane.page
        self.reader.linked_scroll.rebase()
        self.reader.pdf_pane.set_presets_visible(mode is PdfMode.SPLIT)
        self.reader.pdf_pane.set_link_visible(mode is PdfMode.SPLIT)
        self.reader.pdf_pane.setVisible(show_pdf)
        self.reader.note_panel.setVisible(show_note)
        self.reader.fit_sidebar()
        if mode is PdfMode.SPLIT:
            self._apply_split_share(self.reader.state.split_share())
        self._show_mode_buttons()
        self.reader.note_list.show_note_nav()
        self.reader.set_enabled(self.reader.note is not None and not self.reader.is_empty())
        if show_note and not note_was_shown:
            kept, self._hidden_anchor = self._hidden_anchor, None
            hidden_page, self._hidden_page = self._hidden_page, None
            page = self.reader.pdf_pane.page
            turned = sync and hidden_page is not None and page != hidden_page
            note_id = self.reader.note.id if self.reader.note is not None else None
            QTimer.singleShot(
                0, lambda: self._settle_shown_note(note_id, kept, page if turned else None)
            )
            # Synced now too, so the focus goes on the row at once.
            synced = turned and self._sync_note_to_page(page)
            if not synced and focus_in_pane and not show_pdf:
                self.reader.note_view.setFocus(Qt.FocusReason.TabFocusReason)
        if show_pdf and not show_note and focus_in_note:
            self.reader.pdf_pane.focus_page()
        self.show_go_button()

    # Sync the note and the pane on a view switch (task 6.12)

    def _can_sync_views(self) -> bool:
        """Not for an old version, a blank note or a PDF that failed, nor with the setting
        off (each side then keeps its own place)."""
        return (
            self.reader.prefs.get(store.SYNC_VIEWS)
            and self.reader.note is not None
            and self.reader.viewing is None
            and self.pdf_usable()
        )

    def keep_place_for_pane(self) -> None:
        """The note settled while the pane is hidden: its place now is the one to compare
        with when the pane comes back."""
        if self.note_shown() and not self.pdf_pane_shown() and not self.reader.pending_scroll:
            self._pane_hidden_at = self.reader.note_view.scroll_position()

    def _settle_shown_note(
        self, note_id: int | None, kept: tuple[int, int] | None, page: int | None
    ) -> None:
        """The note shows again, laid out: go to ``page``'s row if the pane was turned while
        the note was hidden, else back to where the note was."""
        reveal, self.reveal_on_settle = self.reveal_on_settle, None
        if self.reader.note is None or self.reader.note.id != note_id or not self.note_shown():
            return
        row = self.reader.note_view.row(reveal) if reveal is not None else None
        if reveal is not None and row is not None:  # a crop just inserted (task 8.2)
            self.reader.note_view.reveal(reveal)
            row.setFocus(Qt.FocusReason.OtherFocusReason)
            self.keep_place_for_pane()
            return
        if (page is None or not self._sync_note_to_page(page)) and kept is not None:
            self.reader.note_view.scroll_to(*kept)
        self.keep_place_for_pane()

    def _sync_note_to_page(self, page: int) -> bool:
        """Scroll the note to the first row from ``page`` (or the page standing in for it)
        and focus it: the nearest showing ancestor if it is under a collapsed parent, never
        opening one. In focus mode only the hoisted branch counts. False if no row fits."""
        view = self.reader.note_view
        row = self.row_for_page(page)
        if row is None:
            return False
        shown = row

        def move() -> bool:
            if not view.scroll_to(shown.node_id):
                return False
            editor = view.editor
            if editor is not None and view.editing_row is shown:
                editor.setFocus(Qt.FocusReason.OtherFocusReason)  # keeps its text selection
            else:
                view.focus_row(shown)
            return True

        return view.jump_to(shown.node_id, move)  # smooth, then a glow (task 7.8)

    def pages_with_rows(self) -> list[int]:
        """The pages the whole note's rows came from, in reading order."""
        nodes = (item.node for root in self.reader.note_view.forest for item in root.walk())
        return [node.source_page for node in nodes if node.source_page is not None]

    def row_for_page(self, page: int) -> NodeRow | None:
        """The first row from ``page`` (or the page standing in for it), or its nearest
        showing ancestor; None if it is outside the hoisted branch or no row has a page."""
        view = self.reader.note_view
        target = nearest_page(self.pages_with_rows(), page)
        node_id = first_node_on(shown_items(view), target) if target is not None else None
        if node_id is None:
            return None
        whole = (item.node for root in view.forest for item in root.walk())
        parents = {node.id: node.parent_id for node in whole}
        node_id = shown_node(node_id, parents, lambda i: view.has(i) and not view.is_hidden(i))
        return view.row(node_id) if node_id is not None else None

    def page_for_row(self, node_id: int) -> int | None:
        """The page of a row: one with no page uses the nearest row above it with one,
        else below."""
        nodes = shown_items(self.reader.note_view)
        ids = [item.node.id for item in nodes]
        if node_id not in ids:
            return None
        return page_near_row([item.node.source_page for item in nodes], ids.index(node_id))

    def _turn_pane_to_row(self, node_id: int) -> None:
        """Turn the pane to the page of the row at the top of the note."""
        page = self.page_for_row(node_id)
        if page is not None:
            with self.reader.linked_scroll.quiet():
                self.reader.pdf_pane.show_page(page)

    # Linked scrolling in Split (task 8.6)

    def scroll_linked(self) -> bool:
        """The note and the pane follow each other now: the link is on and both show. Not
        for an old version or a PDF that cannot be shown."""
        return (
            self.reader.prefs.get(store.LINK_SCROLL)
            and self.reader.note is not None
            and self.reader.viewing is None
            and self.effective_pdf_mode() is PdfMode.SPLIT
        )

    def link_paused(self) -> bool:
        """The note must not jump under the cursor, nor under a drag; and until a note just
        opened is back at its place, its scroll says nothing."""
        view = self.reader.note_view
        return view.editing_row is not None or view.drag.dragging or self.reader.pending_scroll

    @Slot(bool)
    def set_scroll_linked(self, on: bool) -> None:
        """The Link button: kept for the app, the same value as the switch in Settings."""
        self.reader.prefs.set(store.LINK_SCROLL, on)  # ``_on_setting`` shows it

    @Slot()
    def toggle_scroll_link(self) -> bool:
        """Ctrl/Cmd+Shift+L, in Split. False elsewhere, where the button does not show."""
        if self.effective_pdf_mode() is not PdfMode.SPLIT:
            return False
        self.set_scroll_linked(not self.reader.prefs.get(store.LINK_SCROLL))
        return True

    def show_scroll_link(self) -> None:
        on = self.reader.prefs.get(store.LINK_SCROLL)
        self.reader.pdf_pane.set_linked(on)
        if on:
            self.reader.linked_scroll.align()

    def _show_mode_buttons(self) -> None:
        has_pdf = self.pdf_path() is not None
        usable = self.pdf_usable()
        problem = self.pdf_problem()
        self.reader.header.want(self.reader.view_modes, has_pdf)
        mode = self.effective_pdf_mode()
        for button_mode, _icon, text in MODE_BUTTONS:
            button = self.reader.mode_buttons[button_mode]
            button.setEnabled(usable)
            button.setChecked(button_mode is mode)
            set_tip(button, "pdf_mode", problem or f"{text} ({{keys}} switches)")
        self.reader.view_modes.setToolTip(problem or "")
        self.reader.view_modes.setAccessibleDescription(problem or "")

    def open_pdf(self, note: Note, *, again: bool) -> None:
        """A note opened: its PDF goes to the worker, and the pane to where this note's
        PDF was left (or its first page with notes, the first time)."""
        path = self.pdf_path()
        self._pdf_pages.open(path)
        if path is not None and not again:
            if self.reader.state.has_pdf_place(note.id):
                place = self.reader.state.pdf_place(note.id)
            else:
                place = PdfPlace(page=first_source_page(self.reader.forest) or 1)
            self.reader.pdf_pane.set_place(place)
        if not again:  # a new note: each side's place is compared afresh (6.12)
            self._pane_hidden_at = None
            self._hidden_page = self.reader.pdf_pane.page if path is not None else None
        self.apply_pdf_mode()

    @Slot()
    def on_pdf_failed(self) -> None:
        self.apply_pdf_mode()

    @Slot(int)
    def on_pdf_opened(self, _count: int) -> None:
        self.show_go_button()

    @Slot()
    def on_pdf_place_changed(self) -> None:
        if self.reader.note is not None and self.pdf_path() is not None:
            self.reader.state.set_pdf_place(self.reader.note.id, self.reader.pdf_pane.place)

    # Split's divider

    def split_share(self) -> float:
        """The note's share of Split's width, as laid out."""
        sizes = self.reader.splitter.sizes()
        total = sum(sizes)
        return (
            sizes[0] / total if total > 0 and len(sizes) == 2 else self.reader.state.split_share()
        )

    @Slot(float)
    def set_split_share(self, share: float) -> None:
        """A divider preset: Note wider, Half and half or PDF wider."""
        self.reader.state.set_split_share(share)
        if self.effective_pdf_mode() is PdfMode.SPLIT:
            self._apply_split_share(share)

    def _apply_split_share(self, share: float) -> None:
        share = clamp_share(share)
        total = sum(self.reader.splitter.sizes()) or 10_000
        self.reader.splitter.setSizes([round(total * share), round(total * (1 - share))])

    @Slot(int, int)
    def on_divider_moved(self, _pos: int, _index: int) -> None:
        if self.effective_pdf_mode() is PdfMode.SPLIT:
            self.reader.state.set_split_share(self.split_share())

    # Go to selected, and Open in PDF viewer

    def selected_source_page(self) -> int | None:
        """The page of the first selected row (or the row in focus), or None."""
        ids = self.reader.tools.selected_ids()
        row = self.reader.note_view.row(ids[0]) if ids else self.reader.note_view.current_row
        return row.page if row is not None else None

    @Slot()
    def show_go_button(self) -> None:
        page = self.selected_source_page() if self.note_shown() else None
        usable = page is not None and self._pdf_pages.load is Load.READY
        self.reader.pdf_pane.set_go_enabled(
            usable, GO_TO_SELECTED_TIP if usable else NO_SOURCE_PAGE_TIP
        )

    @Slot()
    def go_to_selected(self) -> bool:
        page = self.selected_source_page()
        if page is None or not self.pdf_pane_shown():
            return False
        with self.reader.linked_scroll.quiet():  # the note stays on the selected row
            self.reader.pdf_pane.show_page(page)
        return True

    @Slot()
    def open_in_viewer(self) -> Path | None:
        """Copy the kept PDF, read-only, to a temporary folder as ``<note title>.pdf`` and
        open the copy in the system's PDF viewer. The library copy is never touched."""
        note, path = self.reader.note, self.pdf_path()
        if note is None or path is None or not path.is_file():
            return None
        try:
            copy = make_copy(path, note.title)
        except OSError:
            QToolTip.showText(
                self.reader.pdf_pane.more_button.mapToGlobal(QPoint(0, 40)),
                COPY_FAILED_MESSAGE,
                self.reader.pdf_pane,
            )
            return None
        self.reader.url_opener(QUrl.fromLocalFile(str(copy)))
        return copy

    @Slot()
    def open_original(self) -> Path | None:
        """Copy the kept PowerPoint or Word file, read-only, to a temporary folder and open the
        copy in the program the system has for it. The library copy is never touched."""
        note, path = self.reader.note, self.original_path()
        if note is None or path is None:
            return None
        problem, copy = ORIGINAL_MISSING_MESSAGE, None
        if path.is_file():
            try:
                copy = make_copy(path, note.title)
            except OSError:
                problem = ORIGINAL_COPY_FAILED_MESSAGE
        if copy is not None:
            if self.reader.url_opener(QUrl.fromLocalFile(str(copy))) is not False:
                return copy
            problem = NO_PROGRAM_MESSAGE.format(ending=copy.suffix)
        corner = self.reader.more_button.mapToGlobal(QPoint(0, self.reader.more_button.height()))
        QToolTip.showText(corner, problem, self.reader.more_button)
        return None
