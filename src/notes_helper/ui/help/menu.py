"""The Help menu (task 5.3), from the "?" on the side rail or F1 outside edit mode
(``docs/design/Help — Help menu.svg``). Everything in it works offline."""

from __future__ import annotations

from typing import Final

from PySide6.QtWidgets import QMenu, QWidget

GETTING_STARTED_TEXT: Final = "Getting started"
EDITING_GUIDE_TEXT: Final = "Editing guide"
SHORTCUTS_TEXT: Final = "Keyboard shortcuts"
SHOW_TIPS_TEXT: Final = "Show tips again"


class HelpMenu(QMenu):
    """The window connects each action's ``triggered``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("helpMenu")
        self.setTitle("Help")
        self.getting_started_action = self.addAction(GETTING_STARTED_TEXT)
        self.editing_guide_action = self.addAction(EDITING_GUIDE_TEXT)
        self.shortcuts_action = self.addAction(SHORTCUTS_TEXT)
        self.addSeparator()
        self.show_tips_action = self.addAction(SHOW_TIPS_TEXT)
