"""The notes of the open notebook, in the sidebar: new, renamed, moved, deleted, and the next one.

Each note in the sidebar has a ⋮ menu: Rename, Export… (task 5.1, as Markdown, or as a PDF
by task 7.13: the note as last saved, to a folder the reader remembers) and Delete note
(after asking). Rename, or F2, opens the note in edit mode if it is not there already and
puts the cursor in its title, which is a field in the sidebar while the note is edited (one
undo step). F2 opens a collapsed sidebar for it; nothing else does.

New note (task 4.6) makes an "Untitled note" with no PDF at once, after the notebook's
other notes. Until its first Save it opens in edit mode on one empty block
(``core.blank_note``), the cursor in its sidebar title to name it (Enter goes on to the
block), or in the block if the sidebar is collapsed. Leaving it untouched (another note, the
side rail, closing) deletes it; Done keeps it, even empty. A note with no PDF shows no page
tags or page preview.

A note's title and its nodes are independent: only the sidebar renames a note, and no
chapter on the page follows the title.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Qt,
    Slot,
)
from PySide6.QtWidgets import (
    QFileDialog,
)

from notes_helper.core.bin import to_bin_text
from notes_helper.core.blank_note import (
    DEFAULT_TITLE,
)
from notes_helper.core.model import Note
from notes_helper.core.note_order import neighbour_note
from notes_helper.core.source_file import DIALOG_FILTER, is_pdf
from notes_helper.db.repository import SAVE_ERRORS
from notes_helper.ui.overlay import (
    ConfirmPopup,
    popup_open,
    show_not_saved,
    show_popup,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.pdf_side import first_source_page
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.reader.sidebar import SidebarNote
from notes_helper.ui.settings import store

if TYPE_CHECKING:
    pass


def delete_note_message(title: str, source_file: str | None) -> str:
    """A note that does not go to the bin. ``source_file``: its kept original, or None."""
    what = f"“{title}”"
    if source_file is not None:
        what += f" and its copy of the {'PDF' if is_pdf(source_file) else 'original file'}"
    return f"{what} will be deleted. This cannot be undone."


class NoteList(ReaderPart):
    """Does what the sidebar and the empty notebook ask for."""

    @Slot()
    def choose_pdf(self) -> None:
        """The drop zone's "choose a file": pick one or more files (task 7.11), and import
        them into this notebook."""
        paths = self._ask_pdfs()
        if paths:
            self.import_pdf(paths)

    def _ask_pdfs(self) -> list[Path]:
        names, _ = QFileDialog.getOpenFileNames(self.reader, "Choose files", "", DIALOG_FILTER)
        return [Path(name) for name in names]

    def import_pdf(self, paths: list[Path]) -> None:
        if self.reader.notebook_id is not None and paths and self.reader.leave_edit_mode():
            self.reader.save_view_state()
            self.reader.pdf_import_requested.emit(self.reader.notebook_id, list(paths))

    def sidebar_note(self, note: Note) -> SidebarNote:
        """The note's title in the sidebar: as edited, before Save, for the note in edit
        mode. Only titles are listed, not the chapters inside a note."""
        editor = self.reader.editor
        title = editor.title if editor is not None and editor.note_id == note.id else note.title
        return SidebarNote(note.id, title)

    def show_sidebar(self) -> None:
        self.reader.sidebar.set_notes([self.sidebar_note(n) for n in self.reader.notes])
        if self.reader.note is not None:
            self.reader.sidebar.set_current(self.reader.note.id)
        self.show_note_nav()  # the order or a title may have changed

    @Slot(int, int)
    def move_note(self, note_id: int, index: int) -> None:
        """Put a note at ``index`` in the notebook's order and show the new order. The
        open note and the page stay as they are."""
        if self.reader.notebook_id is None or note_id not in {n.id for n in self.reader.notes}:
            return
        self.reader.notes = self.reader.repo.move_note(note_id, index)
        self.show_sidebar()

    # Header actions

    @Slot()
    def on_add(self) -> None:
        if self.reader.notebook_id is not None and self.reader.leave_edit_mode():
            self.reader.save_view_state()
            self.reader.import_requested.emit(self.reader.notebook_id)

    @Slot()
    def new_note(self) -> Note | None:
        """New note (task 4.6): make a blank note called "Untitled note" after the
        notebook's other notes and open it in edit mode. With the sidebar open, the cursor
        goes to its title there, all of it selected, to name it at once (Enter then goes
        to the empty block); with the sidebar collapsed, straight to the empty block."""
        notebook_id = self.reader.notebook_id
        if notebook_id is None or popup_open(self.reader) or not self.reader.leave_edit_mode():
            return None
        self.reader.save_view_state()
        note = self.reader.repo.create_note(notebook_id, DEFAULT_TITLE)
        self.reader.show_notebook(notebook_id, note.id)
        if (
            self.reader.sidebar.is_open
            and self.reader.is_editing()
            and self.reader.note_id == note.id
        ):
            self.reader.sidebar.focus_rename()
        return note

    @Slot(int)
    def delete_note(self, note_id: int | None = None) -> ConfirmPopup | None:
        """Ask, then put a note (the open one by default) in the bin (task 10.2). Deleting the
        open note opens the next one, or the previous one if it was the last; with none
        left, the empty notebook shows. Deleting another note leaves the open one, and
        its edit, as they are."""
        if note_id is None:
            note = self.reader.note
        else:
            note = next((n for n in self.reader.notes if n.id == note_id), None)
        if note is None or self.reader.notebook_id is None or popup_open(self.reader):
            return None
        if self.reader.deletes_for_good(note):
            message = delete_note_message(note.title, note.source_file)
        else:
            message = to_bin_text(note.title, self.reader.prefs.get(store.BIN_KEEP))
        popup = ConfirmPopup("Delete note?", message, "Delete note")
        popup.accepted.connect(lambda: self._delete_chosen(note))
        show_popup(self.reader, popup)
        return popup

    def _delete_chosen(self, note: Note) -> None:
        if note.id not in {n.id for n in self.reader.notes}:
            return  # gone already
        if self.reader.note is not None and self.reader.note.id == note.id:
            self.reader.remove_note(note)
            return
        try:
            self.reader.forget(note, for_good=self.reader.deletes_for_good(note))
        except SAVE_ERRORS as error:
            show_not_saved(self.reader, error)
            return
        self.show_sidebar()
        self.reader.links.refresh_links()
        self.reader.note_deleted.emit(note.id)

    @Slot(str)
    def rename_note(self, title: str) -> bool:
        """Rename the open note in edit mode (one undo step, with the chapter that
        repeats the title). A blank title goes back to the one it had."""
        editor = self.reader.editor
        if editor is None:
            return False
        renamed = editor.rename(title)
        field = self.reader.sidebar.rename_field()
        if field is not None:
            field.set_title(editor.title)  # a blank title shows the one it had again
        return renamed

    @Slot(int, str)
    def on_sidebar_rename(self, note_id: int, title: str) -> None:
        if self.reader.note is not None and self.reader.note.id == note_id:
            self.rename_note(title)

    @Slot()
    def on_rename_done(self) -> None:
        """Enter or Escape in the note's title field: back to the page. A new note's
        cursor goes into its first node, to start writing."""
        editor = self.reader.editor
        first = next(editor.tree.walk(), None) if editor is not None else None
        if self.reader.is_new_note() and first is not None and self.reader.note_view.edit(first.id):
            return
        self.reader.note_view.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(int)
    def rename_from_sidebar(self, note_id: int) -> bool:
        """Rename a note (its sidebar menu, or F2): open it if it is not open, start
        editing it if it is not being edited, so the rename is one undo step, and put the
        cursor in its title field, opening the sidebar if it is collapsed. False if that
        could not happen."""
        if popup_open(self.reader):
            return False
        if self.reader.note is None or self.reader.note.id != note_id:
            self.reader.open_note(note_id)
            if self.reader.note is None or self.reader.note.id != note_id:
                return False
        if self.reader.editor is None and not self.reader.enter_edit_mode():
            return False
        self.reader.sidebar_needed.emit()
        return self.reader.sidebar.focus_rename()

    @Slot()
    def start_notebook_rename(self) -> bool:
        """Show the notebook name as a field in the header, all of it selected. Not while
        a note is being edited."""
        if (
            self.reader.notebook_id is None
            or self.reader.editor is not None
            or popup_open(self.reader)
        ):
            return False
        self.reader.name_edit.set_title(self.reader.notebook_name)
        self.reader.header.want(self.reader.title_label, False)
        self.reader.header.want(self.reader.name_edit, True)
        self.reader.name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.reader.name_edit.selectAll()
        return True

    @Slot(str)
    def rename_notebook(self, name: str) -> bool:
        """Store a new name for the notebook. A blank or unchanged name changes
        nothing."""
        name = name.strip()
        notebook_id = self.reader.notebook_id
        if notebook_id is None or not name or name == self.reader.notebook_name:
            self.reader.name_edit.set_title(self.reader.notebook_name)
            return False
        try:
            self.reader.repo.update_notebook(notebook_id, name=name)
        except SAVE_ERRORS as error:
            self.reader.name_edit.set_title(self.reader.notebook_name)
            message = show_not_saved(self.reader, error)
            message.closed.connect(
                lambda: self.reader.title_label.setFocus(Qt.FocusReason.OtherFocusReason)
            )
            return False
        self.reader.notebook_name = name
        self.reader.name_edit.set_title(name)
        self.reader.set_title(name)
        self.reader.notebook_renamed.emit(notebook_id)
        return True

    @Slot()
    def end_notebook_rename(self) -> None:
        if not self.reader.name_edit.isVisible():
            return
        refocus = self.reader.name_edit.hasFocus()
        self.reader.header.want(self.reader.name_edit, False)
        self.reader.header.want(self.reader.title_label, True)
        if refocus:
            self.reader.title_label.setFocus(Qt.FocusReason.OtherFocusReason)

    def notes_added(self) -> None:
        """An import put notes in the notebook on show (task 9.29): list them. The open note
        stays as it is; a notebook that was empty shows its first note."""
        if self.reader.notebook_id is None:
            return
        if self.reader.note is None:
            self.reader.show_notebook(self.reader.notebook_id)
            return
        self.reader.notes = self.reader.repo.list_notes(self.reader.notebook_id)
        self.show_sidebar()

    # Previous and next note (task 6.8)

    def neighbour(self, step: int) -> Note | None:
        """The note ``step`` places from the open one in the sidebar (-1 or 1), or None."""
        note_id = self.reader.note.id if self.reader.note is not None else None
        return neighbour_note(self.reader.notes, note_id, step)

    def show_note_nav(self) -> None:
        """The end-of-note bar and the PDF only buttons, for the note now open."""
        before, after = self.neighbour(-1), self.neighbour(1)
        titles = (
            before.title if before is not None else None,
            after.title if after is not None else None,
        )
        # Not while editing: a key pressed by accident never ends an edit.
        reading = (
            self.reader.note is not None
            and self.reader.viewing is None
            and self.reader.editor is None
        )
        self.reader.note_view.set_neighbours(*titles, allowed=reading)
        pdf_only = reading and self.reader.pdf.effective_pdf_mode() is PdfMode.PDF
        self.reader.pdf_pane.set_note_nav(pdf_only, *titles)

    @Slot()
    def previous_note(self) -> bool:
        return self.go_to_note(-1)

    @Slot()
    def next_note(self) -> bool:
        return self.go_to_note(1)

    def go_to_note(self, step: int) -> bool:
        """Previous (-1) or Next (1) note: opened as from the sidebar, at its top, the focus
        on its first row (in PDF only, on the page, at the note's first page). False if
        there is none, or in edit mode or a version: a key pressed by accident never ends
        an edit."""
        target = self.neighbour(step)
        if target is None or self.reader.viewing is not None or self.reader.editor is not None:
            return False
        self.reader.open_at_top = True
        self.on_sidebar_note(target.id)
        if self.reader.note_id != target.id:
            self.reader.open_at_top = False
            return False
        self.reader.apply_scroll()
        if self.reader.pdf.effective_pdf_mode() is PdfMode.PDF:
            self.reader.pdf_pane.focus_page()
        elif self.reader.editor is None:
            shown = self.reader.note_view.shown_ids()
            first = self.reader.note_view.row(shown[0]) if shown else None
            if first is not None:
                self.reader.note_view.focus_row(first)
            else:
                self.reader.note_view.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    @Slot(int)
    def on_sidebar_note(self, note_id: int) -> None:
        """A note clicked in the sidebar. In PDF only, the pane goes to its first page
        with notes, as a chapter's first ``source_page``."""
        self.reader.open_note(note_id)
        if (
            self.reader.note_id != note_id
            or self.reader.pdf.effective_pdf_mode() is not PdfMode.PDF
        ):
            return
        page = first_source_page(self.reader.forest)
        if page is not None:
            self.reader.pdf_pane.show_page(page)
