"""What the parts of ``ReaderScreen`` have in common."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QObject,
)

from notes_helper.core.model import TreeNode
from notes_helper.ui.reader.note_view import NoteView

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen


def shown_items(view: NoteView) -> list[TreeNode]:
    """Every node the view shows (the hoisted branch, or the whole note)."""
    return [item for root in view.shown_forest for item in root.walk()]


class ReaderPart(QObject):
    """A part of ``ReaderScreen`` with a job of its own. The screen owns it."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self.reader = reader
