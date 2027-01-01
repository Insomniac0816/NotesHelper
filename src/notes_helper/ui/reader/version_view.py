"""Version history (task 6.1): ⋮ in the header opens the history panel beside the note
(``HistoryPanel``): the note's versions newest first. Choosing one shows it read-only (Edit
waits; nothing of the note's place or collapse state is kept for it); "Current note",
closing the panel, another note or Edit go back. Restore copies the version back as a new
version; it is unavailable in edit mode.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)

from notes_helper.core.reading import reading_stats
from notes_helper.db.repository import SAVE_ERRORS
from notes_helper.importer.pipeline import library_path
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store

if TYPE_CHECKING:
    pass

NOT_RESTORED_TEXT: Final = (
    "This version could not be restored ({error}). The note is as it was. Try again."
)


class VersionView(ReaderPart):
    """The history panel, and the version shown in place of the note."""

    def toggle_history(self) -> None:
        self.set_history_open(not self.is_history_open())

    # Version history (task 6.1)

    def is_history_open(self) -> bool:
        return self.reader.history_panel.isVisibleTo(self.reader)

    def viewing_version(self) -> int | None:
        """The version on show read-only, or None for the note as it is."""
        return self.reader.viewing

    @Slot(bool)
    def set_history_open(self, open_: bool) -> None:
        """Open or close the history panel. Closing it goes back to the note as it is."""
        open_ = open_ and self.reader.note is not None
        if not open_:
            self.view_current()
        self.reader.history_panel.setVisible(open_)
        self.reader.fit_sidebar()
        self.reader.history_action.setChecked(open_)
        if open_:
            self.show_versions()

    def show_versions(self) -> None:
        if self.is_history_open() and self.reader.note is not None:
            self.reader.history_panel.set_versions(
                self.reader.repo.list_versions(self.reader.note.id), self.reader.viewing
            )

    @Slot(int)
    def view_version(self, version_id: int) -> bool:
        """Show one of the open note's versions read-only. Not in edit mode."""
        note = self.reader.note
        version = self.reader.repo.get_version(version_id)
        if note is None or version is None or version.note_id != note.id or self.reader.editor:
            return False
        if self.reader.viewing is None:
            self.reader.save_view_state()  # the note's own place, before the version replaces it
        self.reader.viewing = version_id
        self.reader.note_view.blanks.set_study(None)
        self.reader.marker.stop_keeping()
        self.reader.note_view.text_select.allowed = False
        self.reader.forest = self.reader.repo.version_tree(version_id).to_forest()
        self.reader.note_view.preset_hoist(None)  # a version shows whole
        self.reader.note_view.links.preset_links(
            note.id, note.notebook_id, *self.reader.links.links_shown()
        )
        self.reader.hoist_bar.set_path("", [])
        self.reader.note_view.set_note(
            self.reader.forest,
            set(),
            text_size=self.reader.prefs.get(store.TEXT_SIZE),
            show_pages=note.source_file is not None,
            pages_open=self.reader.pdf.pdf_path() is not None,
            image_path=lambda stored: library_path(self.reader.library_dir, stored),
        )
        self.reader.reading_pill.set_stats(reading_stats(self.reader.forest))
        self.reader.set_enabled(True)
        self.reader.finder.find(None, jump=False)
        self.reader.note_view.scroll_to_top()
        self.reader.note_list.show_note_nav()
        return True

    @Slot()
    def view_current(self) -> None:
        """Back from a version to the note as it is, where it was left."""
        if self.reader.viewing is None or self.reader.note is None:
            return
        self.reader.viewing = None
        self.reader.open(self.reader.note)

    @Slot(int, str)
    def rename_version(self, version_id: int, name: str) -> None:
        self.reader.history_panel.update_version(self.reader.repo.rename_version(version_id, name))

    @Slot(int)
    def restore_version(self, version_id: int) -> bool:
        """Copy a version back as the note, recorded as a new version. Not in edit mode. If
        that fails the note stays as it is, undo included, and the banner says so."""
        note = self.reader.note
        version = self.reader.repo.get_version(version_id)
        if note is None or version is None or version.note_id != note.id or self.reader.editor:
            return False
        try:
            self.reader.repo.restore_version(version_id)
        except SAVE_ERRORS as error:
            self.reader.save_banner.show_text(NOT_RESTORED_TEXT.format(error=error))
            return False
        self.reader.save_banner.hide()  # a restore that failed before
        self.reader.editing.kept.drop(note.id)  # undo across Save ends here (task 6.10)
        self.reader.reload_note()  # the note, its title in the sidebar and the history again
        return True
