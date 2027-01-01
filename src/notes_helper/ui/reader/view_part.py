"""What the parts of ``NoteView`` have in common."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


class ViewPart(QObject):
    """A part of ``NoteView`` with a job of its own. The view owns it."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self.view = view
        self.page = view.page
