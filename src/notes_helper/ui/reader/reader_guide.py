"""Help beside the note: Getting started's banner (tasks 7.9 and 7.10), and the editing guide.

Help (task 5.3): Ctrl/Cmd+E starts editing (and saves, as the Edit button does); every icon
button's tooltip names its keys. A search that finds nothing says "No matches".
The editing guide is a side panel at the right of the note, under the edit bar, opened by
F1 in edit mode (the window's Help key) or Help > Editing guide on the rail; it never
takes the focus, so typing goes on, and it stays open or closed as the student last left it
(a setting). Its link asks for the Getting started notebook's editing chapter
(``guide_chapter_requested``).
The first time in edit mode a one-time tip points to it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Qt,
    QUrl,
    Slot,
)
from PySide6.QtWidgets import (
    QApplication,
)

from notes_helper.core.guide import GUIDE_LINKS
from notes_helper.core.model import Notebook
from notes_helper.db.files import duplicate_notebook
from notes_helper.ui.overlay import (
    MessagePopup,
    popup_open,
    show_popup,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

COPY_GUIDE_ERROR: Final = "The notebook could not be copied"


class ReaderGuide(ReaderPart):
    """The practice banner, the guide's copy and the editing guide panel."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._guide_copy: tuple[int, int] | None = None  # (the guide, its last copy): 7.10
        self.guide_while_reading = False

    def set_practice_banner(self, shown: bool) -> None:
        """Show the practice-notebook banner (in Getting started), or hide it. The notice
        of a copy stays only while the same guide is shown: made again, it starts clean."""
        copied = self._guide_copy
        if not shown or copied is None or copied[0] != self.reader.notebook_id:
            self._guide_copy = None
            self.reader.practice_banner.reset()
        self.reader.practice_banner.setVisible(shown)
        self.sync_guide_links()

    def sync_guide_links(self) -> None:
        """The links of the guide note on show (task 7.14), in the practice banner."""
        note = self.reader.note
        links = GUIDE_LINKS.get(note.title, ()) if note is not None else ()
        self.reader.practice_banner.set_links(
            links if self.reader.practice_banner.isVisibleTo(self.reader) else ()
        )

    @Slot(str)
    def open_guide_link(self, url: str) -> None:
        """Open a guide link in the browser (only on its click), focus back on the note."""
        self.reader.url_opener(QUrl(url))
        self.reader.focus_note()

    @Slot()
    def copy_guide(self) -> Notebook | None:
        """Copy to my notebooks (task 7.10): the Getting started notebook becomes an ordinary
        notebook. In edit mode the note is saved first, as Done does (task 8.29), so the copy
        has everything on screen; if it cannot be saved nothing is copied. The focus goes
        back to the note."""
        if not self.reader.practice_banner.isVisible() or popup_open(self.reader):
            return None
        if self.reader.editor is not None and not self.reader.save_edits():
            return None
        return self._copy_guide_now()

    def _copy_guide_now(self) -> Notebook | None:
        notebook_id = self.reader.notebook_id
        if notebook_id is None:
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            copy = duplicate_notebook(self.reader.repo, notebook_id, self.reader.library_dir)
        except OSError as error:
            show_popup(self.reader, MessagePopup(COPY_GUIDE_ERROR, f"{error.strerror or error}."))
            return None
        finally:
            QApplication.restoreOverrideCursor()
        self._guide_copy = (notebook_id, copy.id)
        self.reader.practice_banner.show_copied(copy.name)
        self.reader.focus_note()
        return copy

    @Slot()
    def open_guide_copy(self) -> None:
        """The notice's Open copy: the copy opens as any notebook; leaving the guide so
        resets it the next time it is opened."""
        copied = self._guide_copy
        if copied is not None and not popup_open(self.reader):
            self.reader.copy_open_requested.emit(copied[1])

    def set_guide_close(self, tip: str | None) -> None:
        """Show the close button of Getting started with ``tip`` ("Back to your note"),
        or hide it (None)."""
        button = self.reader.close_guide_button
        if tip is not None:
            button.setToolTip(tip)
        self.reader.header.want(button, tip is not None)

    # The editing guide (task 5.3)

    def is_editing_guide_open(self) -> bool:
        return self.reader.editing_guide.isVisibleTo(self.reader)

    @Slot()
    def toggle_editing_guide(self) -> None:
        self.set_editing_guide_open(not self.reader.prefs.get(store.EDITING_GUIDE_OPEN))

    def set_editing_guide_open(self, open_: bool) -> None:
        """Open or close the guide; it stays so until the student changes it."""
        self.reader.prefs.set(store.EDITING_GUIDE_OPEN, open_)
        self.guide_while_reading = open_ and self.reader.editor is None  # Help > Editing guide
        self.show_editing_guide()

    def show_editing_guide(self) -> None:
        """The guide is for editing (task 5.9): shown in edit mode while its setting is
        on, and while reading only when opened on purpose (Help > Editing guide). Leaving
        edit mode hides it; the setting brings it back when editing starts again."""
        open_ = self.reader.prefs.get(store.EDITING_GUIDE_OPEN)
        shown = open_ and (self.reader.editor is not None or self.guide_while_reading)
        if shown:
            self.reader.editing_guide.build()
        self.reader.editing_guide.setVisible(shown)
        self.reader.fit_sidebar()
