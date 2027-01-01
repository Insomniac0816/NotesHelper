"""Changes made while reading, stored at once: highlights (task 9.28), and for flashcards the
same way to store them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)
from PySide6.QtWidgets import (
    QToolTip,
)

from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.history import EditSession
from notes_helper.core.marks import Format
from notes_helper.core.text_selection import TextSpan
from notes_helper.core.tree import Tree
from notes_helper.db.repository import SAVE_ERRORS
from notes_helper.ui.editor.note_editor import KeptEdit
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.highlight_popup import ONLY_COPY_TEXT
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.reader.table_row import TableRow

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

HIGHLIGHT_NOT_SAVED_TEXT: Final = "The highlight could not be saved ({error})."
UNDO_NOT_SAVED_TEXT: Final = "The highlights could not be changed ({error})."


class ReadingMarks(ReaderPart):
    """Highlights made while reading, and their undo."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        # Highlights made while reading since the note was opened (task 9.28): how many of the
        # newest undo steps are one, and how many of them were undone.
        self.marks_made = self.marks_undone = 0

    # Highlighting while reading (task 9.28)

    def _reading_spans(self) -> list[TextSpan]:
        """The text to highlight while reading: what is selected, else all of the row in use."""
        view = self.reader.note_view
        if view.text_select.active:
            return view.text_select.spans()
        node_id = view.focused_node()
        node = view.shown_node(node_id) if node_id is not None else None
        return [TextSpan(node.id, 0, len(node.content))] if node is not None else []

    def can_highlight_text(self) -> bool:
        tree = Tree.from_forest(self.reader.forest)
        return toolbar_choices.can_highlight(tree, self._reading_spans())

    @Slot(object)
    def highlight_reading(self, colour: Format | None, *, toggle: bool = False) -> bool:
        """Highlight the selected text, or the row in use, while reading: in ``colour``, or
        with None (or ``toggle``, if all of it is highlighted) not at all. One undo step,
        stored at once with no version. False if that could not be done, or changed nothing.
        The page does not move, and the focus stays on the note."""
        if (
            not self.reader.note_view.text_select.possible()
            or self.reader.note is None
            or popup_open(self.reader)
        ):
            return False
        if colour is not None and not toggle:
            self.reader.text_tools.highlight_colour = colour
        spans = self._reading_spans()
        tree = Tree.from_forest(self.reader.forest)
        if not toolbar_choices.can_highlight(tree, spans):
            if spans:
                self._say_only_copy()
            return False
        if toggle and colour is not None:
            commands = toolbar_choices.toggle_text_highlight(tree, spans, colour)
        else:
            commands = toolbar_choices.set_text_highlight(tree, spans, colour)
        after = tree
        if commands:
            label = toolbar_choices.HIGHLIGHT_LABEL
            stored = self.store_reading(
                tree, lambda session: session.push_all(label, commands), HIGHLIGHT_NOT_SAVED_TEXT
            )
            if stored is None and not self.reader.marker.keeping:
                self.keep_focus_on_note()
                return False  # it is still selected, to try again
            if stored is not None:
                after = stored
                self.marks_made, self.marks_undone = self.marks_made + 1, 0
        self.reader.note_view.text_select.clear()
        self._show_marks(tree, after)
        self.keep_focus_on_note()
        return after is not tree

    def _say_only_copy(self) -> None:
        """A table's cells are plain text, so nothing there takes a highlight."""
        view = self.reader.note_view
        end = view.text_select.end_rect()
        row = view.last_focused_row()
        if end is not None:
            QToolTip.showText(view.viewport().mapToGlobal(end.bottomLeft()), ONLY_COPY_TEXT, view)
        elif isinstance(row, TableRow):
            QToolTip.showText(row.mapToGlobal(row.rect().center()), ONLY_COPY_TEXT, row)
        if self.reader.marker.keeping:
            view.text_select.clear()

    def undo_reading(self, *, redo: bool = False) -> bool:
        """Ctrl/Cmd+Z (or redo) while reading: only for highlights made while reading since the
        note was opened, never for an edit or a flashcard. False if there is none."""
        note = self.reader.note
        left = self.marks_undone if redo else self.marks_made
        if note is None or not left or not self.reader.note_view.text_select.possible():
            return False
        tree = Tree.from_forest(self.reader.forest)
        if self.reader.editing.kept_edit(tree, note) is None:  # the note changed some other way
            self.marks_made = self.marks_undone = 0
            return False
        after = self.store_reading(
            tree,
            lambda session: session.history.redo() if redo else session.history.undo(),
            UNDO_NOT_SAVED_TEXT,
        )
        if after is not None:
            step = 1 if redo else -1
            self.marks_made += step
            self.marks_undone -= step
            self.reader.note_view.text_select.clear()
            self._show_marks(tree, after)
        self.keep_focus_on_note()
        return after is not None

    def _show_marks(self, before: Tree, after: Tree) -> None:
        """Only the highlights changed: draw the rows with other ones, and no more."""
        changed = [node for node in after.walk() if node != before[node.id]]
        if changed:
            self.reader.note_view.update_nodes(changed)  # and with it ``forest``
            self.reader.study.show_study()  # one hidden for study may have gone or come back

    def keep_focus_on_note(self) -> None:
        """The keyboard is on the note, and the page stays where it is."""
        focused = self.reader.window().focusWidget()
        view = self.reader.note_view
        if focused is None or not (focused is view or view.isAncestorOf(focused)):
            view.focus_last_row()

    def store_reading(
        self, tree: Tree, change: Callable[[EditSession], object], failed: str
    ) -> Tree | None:
        """A change made while reading (a flashcard, a highlight): ``change`` one step on the
        note's undo history, and store the note at once, with no version of its own. Returns
        the note as it is now, for the caller to draw. None if it could not be stored, which the
        strip above the note says (``failed``): nothing has changed then."""
        note = self.reader.note
        assert note is not None
        kept = self.reader.editing.kept_edit(tree, note)
        session = EditSession(
            tree, title=note.title, note_id=note.id, kept=kept.history if kept else None
        )
        change(session)
        try:
            self.reader.repo.save_tree(note.id, session.save(), version=False)
        except SAVE_ERRORS as error:
            self.reader.card_notice.show_text(failed.format(error=error))
            return None
        self.reader.card_notice.hide()  # a failure before this one
        history = session.kept
        assert history is not None
        pictures = kept.pictures if kept is not None else {}
        self.reader.editing.kept.put(
            note.id, history.tree, history.title, KeptEdit(history, pictures)
        )
        if kept is None:  # the steps before are gone
            self.marks_made = self.marks_undone = 0
        return history.tree
