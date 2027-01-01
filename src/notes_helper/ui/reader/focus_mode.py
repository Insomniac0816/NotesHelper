"""Focus mode (task 6.2, "hoisting" in the code, ``docs/design/Reader — Hoisted.svg``): the
focus mode button in the header, a row's context menu ("Focus on section") or Alt+Right
shows only the focused row's branch, reading or editing
(``NoteView.set_hoist``). The breadcrumb bar above the page leads back out: the note's
title shows the whole note, an ancestor hoists there; Alt+Left or Escape (once nothing
else uses it) steps out one level. Search stays in the branch and the bar says how many
matches are outside. The hoist is view state, kept per note with the scroll position;
deleting the hoisted node leaves the reader on its parent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)
from PySide6.QtWidgets import (
    QToolTip,
)

from notes_helper.core.hoist import path_to
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import (
    shortcut,
)

if TYPE_CHECKING:
    pass

HOIST_PICK_TEXT: Final = "Click a row first: focus mode shows only that row and what is under it."
# The default keys of focus mode (6.2) and the outline (6.3), in the shortcut table since
# task 6.15 (recordable there). Alt+Up/Down and Ctrl+Shift+Up/Down
# move rows; Alt+Left/Right were free.
HOIST_KEYS: Final = shortcut("hoist").keys
STEP_OUT_KEYS: Final = shortcut("step_out").keys


class FocusMode(ReaderPart):
    """Shows one branch of the note, and the way out of it."""

    def hoist(self, node_id: int | None) -> bool:
        """Show only ``node_id`` and its subtree (None: the whole note). False if there is
        no note on show, or a version is."""
        if self.reader.note is None or self.reader.viewing is not None:
            return False
        return self.reader.note_view.set_hoist(node_id)

    @Slot()
    def hoist_selected(self) -> bool:
        """Hoist the row the student is on (focused, current or selected). With none,
        say how to pick one. The focus stays on the page, on that row."""
        view = self.reader.note_view
        chosen = (
            self.reader.outline.current_id() if self.reader.outliner.outline_has_focus() else None
        )
        if chosen is not None:  # Alt+Right in the outline: its entry
            return self.reader.outliner.focus_on_section(chosen)
        node_id = view.focused_node()
        if node_id is None:
            self._say_pick_a_row()
            return False
        if not self.hoist(node_id):
            return False
        row = view.row(node_id)
        if row is not None:
            view.focus_row(row)  # the keyboard carries on in the branch, no click needed
        return True

    def _say_pick_a_row(self) -> None:
        crowded = self.reader.header.crowded_out(self.reader.hoist_button)
        button = self.reader.more_button if crowded else self.reader.hoist_button
        at = button.mapToGlobal(button.rect().bottomLeft())
        QToolTip.showText(at, HOIST_PICK_TEXT, button)

    @Slot()
    def step_out(self) -> bool:
        """One level out of the hoisted branch. False if nothing is hoisted."""
        return self.reader.viewing is None and self.reader.note_view.step_out()

    def hoist_key_allowed(self) -> bool:
        return (
            self.reader.isVisible()
            and not popup_open(self.reader)
            and not self.reader.pdf_pane.has_focus_inside()
            and self.reader.pdf.note_shown()
        )

    @Slot()
    def on_hoist_changed(self) -> None:
        """Keep the hoist with the note's view state, show the breadcrumb, and find
        again in what is shown."""
        if self.reader.note is None or self.reader.viewing is not None:
            return
        self.reader.state.set_hoist(self.reader.note.id, self.reader.note_view.hoist)
        self.show_hoist()
        self.reader.finder.refresh_search()

    def hoist_from_menu(self) -> None:
        if (
            self.reader.note_view.focused_node() is None
            and not self.reader.outliner.outline_has_focus()
        ):
            self.reader.focus_note()  # before the hint, which a change of focus would close
            self._say_pick_a_row()
            return
        self.hoist_selected()

    def show_hoist(self) -> None:
        root = self.reader.note_view.hoist
        note = self.reader.note
        shown = self.reader.prefs.get(store.SHOW_BREADCRUMB)  # task 6.15
        if root is None or note is None or self.reader.viewing is not None or not shown:
            self.reader.hoist_bar.set_path("", [])
            return
        title = self.reader.editor.title if self.reader.editor is not None else note.title
        self.reader.hoist_bar.set_path(title, path_to(self.reader.forest, root))
