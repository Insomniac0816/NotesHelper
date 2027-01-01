"""Flashcards in the reader (task 8.8): making them, drilling them, and the way back to a review."""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING, Final

from notes_helper.core import toolbar as toolbar_choices
from notes_helper.core.tree import Tree
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.reader.row_menus import card_count, cards_text

if TYPE_CHECKING:
    pass

PICK_A_CARD_TEXT: Final = "Click the row with the question first, then make it a flashcard."
CARD_NOT_SAVED_TEXT: Final = "The flashcard could not be saved ({error})."
FROM_BOX_TEXT: Final = "Opened from the Card box."


class ReaderCards(ReaderPart):
    """Makes cards of rows, and asks for drills."""

    def card_key(self) -> None:
        if self.reader.isVisible() and self.reader.pdf.note_shown():
            self.toggle_card()

    def toggle_card(self, ids: Collection[int] | None = None) -> bool:
        """Make the rows ``ids`` flashcards, or cards no longer if all of them are: else the
        selected rows in edit mode, or the row in use while reading. One undo step; while
        reading it is stored at once. A row with nothing under it cannot be a card: the strip
        above the note says so. The focus stays on the row."""
        if self.reader.note is None or self.reader.viewing is not None or popup_open(self.reader):
            return False
        editor, view = self.reader.editor, self.reader.note_view
        if ids is None:
            node_id = view.focused_node()
            ids = self.reader.tools.selected_ids() if editor is not None else ()
            ids = ids or (() if node_id is None else (node_id,))
        tree = editor.tree if editor is not None else Tree.from_forest(self.reader.forest)
        ids = toolbar_choices.in_order(tree, ids)
        state = toolbar_choices.card_state(tree, ids)
        if state is None:
            self.reader.card_notice.show_text(
                toolbar_choices.NO_ANSWER_TEXT if ids else PICK_A_CARD_TEXT
            )
            self._focus_card_row(ids)
            return False
        self.reader.card_notice.hide()
        if editor is not None:
            done = editor.set_card(ids, not state)
        else:
            done = self._store_cards(tree, ids, not state)
        self._focus_card_row(ids)
        return done

    def _focus_card_row(self, ids: Collection[int]) -> None:
        """The keyboard is on one of the rows acted on, or in the text being typed."""
        focused = self.reader.note_view.focused_node()
        window = self.reader.window()
        inside = self.reader.note_view.isAncestorOf(window.focusWidget() or window)
        if ids and not (inside and focused in ids):
            self.reader.page_tools.focus_menu_row(next(iter(ids)))
        elif not inside:
            self.reader.focus_note()

    def _store_cards(self, tree: Tree, ids: Collection[int], card: bool) -> bool:
        """Reading: the change is stored at once, with no version of its own, and is a step
        in the note's undo history for the next time it is edited."""
        note = self.reader.note
        assert note is not None
        label = toolbar_choices.CARD_LABEL if card else toolbar_choices.NO_CARD_LABEL
        commands = toolbar_choices.set_card(tree, ids, card)
        stored = self.reader.marks.store_reading(
            tree, lambda session: session.push_all(label, commands), CARD_NOT_SAVED_TEXT
        )
        if stored is None:
            return False
        self.reader.marks.marks_made = self.reader.marks.marks_undone = (
            0  # undo while reading stops here (9.28)
        )
        self.reader.forest = self.reader.repo.load_tree(note.id)
        self.reader.note_view.refresh(self.reader.forest)
        return True

    def drill_branch(self, node_id: int) -> None:
        self._ask_drill(self.reader.note_id, node_id)

    def drill_note(self) -> None:
        self._ask_drill(self.reader.note_id)

    def drill_notebook(self) -> None:
        self._ask_drill()

    def _ask_drill(self, note_id: int | None = None, node_id: int | None = None) -> None:
        """An open edit is saved first, as leaving the note saves it (task 8.29): the drill
        asks what the note says now. If it cannot be saved, the note stays."""
        if self.reader.notebook_id is None:
            return
        if not self.reader.leave_edit_mode():
            self.reader.focus_note()
            return
        if node_id is not None:
            node_id = self.reader.editing.new_ids.get(node_id, node_id)
        self.reader.drill_requested.emit(self.reader.notebook_id, note_id, node_id)

    def card_counts(self) -> tuple[int, int]:
        """The cards of the open note, as it is on show, and of the whole notebook."""
        if self.reader.notebook_id is None or self.reader.viewing is not None:
            return 0, 0
        forest = self.reader.editor.forest if self.reader.editor is not None else self.reader.forest
        here, note_id = card_count(forest), self.reader.note_id
        others = [
            c for c in self.reader.repo.list_cards(self.reader.notebook_id) if c.note_id != note_id
        ]
        return here, here + len(others)

    def show_review_waits(self, left: int | None) -> None:
        """The strip above the note while a review waits with ``left`` cards (0: it shows
        what came of it, None: there is none)."""
        if left is None:
            self.reader.review_notice.hide()
        elif left:
            self.reader.review_notice.show_text(f"Review paused, {cards_text(left)} left.")
        else:
            self.reader.review_notice.show_text("Review finished.")

    def show_from_box(self, on: bool) -> None:
        """The strip above a note opened from the Card box (task 9.12), with the way back."""
        if on:
            self.reader.box_notice.show_text(FROM_BOX_TEXT)
        else:
            self.reader.box_notice.hide()
