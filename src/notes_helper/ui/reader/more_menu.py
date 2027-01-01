"""The menus of the header (task 8.27) and of "+" in the sidebar, and where the keyboard goes
after them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)
from PySide6.QtGui import (
    QAction,
)

from notes_helper.ui import full_screen
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.reader.row_menus import cards_text
from notes_helper.ui.shortcuts import (
    tip_keys,
)
from notes_helper.ui.themed import set_icon

if TYPE_CHECKING:
    pass

DRILL_NOTE_TEXT: Final = "Drill this note"  # in the menu of the header (task 8.8)
DRILL_NOTEBOOK_TEXT: Final = "Drill this notebook"
HISTORY_TIP: Final = "Version history"
HOIST_TEXT: Final = "Focus mode"
RESET_STUDY_TEXT: Final = "Reset"
REVEAL_ALL_TEXT: Final = "Reveal all"
OPEN_ORIGINAL_TEXT: Final = "Open original"


class MoreMenu(ReaderPart):
    """Fills and opens the menus."""

    def menu_action(self, icon: str, slot: Callable[[], object]) -> QAction:
        action = QAction(self.reader)
        set_icon(action, icon, "text")
        action.triggered.connect(lambda _checked=False: slot())
        return action

    @Slot()
    def open_header_menu(self) -> None:
        """⋮: what the header has no room for now, then what is always there."""
        crowded = self.reader.header.crowded_out
        study = crowded(self.reader.reset_study_button)
        full_text = full_screen.LEAVE_TEXT if self.reader.full_screen else full_screen.ENTER_TEXT
        set_icon(self.reader.full_action, full_screen.icon_name(self.reader.full_screen), "text")
        in_note, in_notebook = self.reader.cards.card_counts()
        groups = (
            [
                (self.reader.reset_study_action, RESET_STUDY_TEXT, None),
                (self.reader.reveal_all_action, REVEAL_ALL_TEXT, None),
            ]
            if study
            else [],
            [
                (action, text, key)
                for button, action, text, key in (
                    (self.reader.hoist_button, self.reader.hoist_action, HOIST_TEXT, "hoist"),
                    (self.reader.full_button, self.reader.full_action, full_text, full_screen.NAME),
                )
                if crowded(button)
            ],
            [
                (self.reader.collapse_all_action, "Collapse all", "collapse_all"),
                (self.reader.expand_all_action, "Expand all", "expand_all"),
            ],
            [
                (action, f"{text}\t{cards_text(count)}", None)
                for action, text, count in (
                    (self.reader.drill_note_action, DRILL_NOTE_TEXT, in_note),
                    (self.reader.drill_notebook_action, DRILL_NOTEBOOK_TEXT, in_notebook),
                )
                if count
            ],
            [(self.reader.open_original_action, OPEN_ORIGINAL_TEXT, None)]
            if self.reader.pdf.can_open_original()
            else [],
            [(self.reader.history_action, HISTORY_TIP, None)],
        )
        # Version history is ticked while its panel is open.
        look = (
            ("check", "accent") if self.reader.versions.is_history_open() else ("history", "text")
        )
        set_icon(self.reader.history_action, *look)
        menu = self.reader.more_menu
        menu.clear()
        for group in groups:
            if group and not menu.isEmpty():
                menu.addSeparator()
            for action, text, key in group:
                action.setText(f"{text}\t{tip_keys(key)}" if key else text)
                menu.addAction(action)
        menu.open()

    def after_header_menu(self) -> None:
        """⋮ closed, and what was chosen is done: the keyboard goes to the note, unless it
        is there already, or somewhere the choice put it."""
        if self.reader.note is None or popup_open(self.reader) or not self.reader.isVisible():
            return
        focused = self.reader.window().focusWidget()
        if focused is None or not focused.isVisible() or self.reader.header.isAncestorOf(focused):
            self.reader.focus_note()

    def after_add_menu(self) -> None:
        """The menu of "+" closed with nothing chosen: the keyboard goes back to the note."""
        if (
            self.reader.note is not None
            and self.reader.isVisible()
            and self.reader.add_button.hasFocus()
        ):
            self.reader.focus_note()
