"""One-time tips (task 5.3): each shows once, can be dismissed, and is remembered with
the other settings (``AppSettings.tip_seen``). Show tips again (Help menu, Settings) makes
them all show once more.

A tip counts as seen as soon as it shows, so it does not come back even if the student
leaves it without dismissing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.themed import set_icon


@dataclass(frozen=True)
class Tip:
    name: str
    text: str  # may hold {help}: the keys of Help

    def message(self) -> str:
        return self.text.format(help=tip_keys("help"))


REVIEW_TIP: Final = Tip(
    "review_restore",
    "Tip: items left out are kept, not deleted. Restore brings one back into the note.",
)
EDIT_TIP: Final = Tip(
    "editing_guide",
    "Tip: the ? at the end of this bar, or {help}, opens the editing guide. "
    "It stays open beside the note while you type.",
)
TIPS: Final = (REVIEW_TIP, EDIT_TIP)


class TipBanner(QFrame):
    """A tip, with a button to dismiss it. Hidden until ``show_tip()``."""

    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tipBanner")
        self.tip: Tip | None = None
        self.label = QLabel()
        self.label.setObjectName("tipText")
        self.label.setWordWrap(True)
        self.dismiss_button = QToolButton()
        self.dismiss_button.setProperty("role", "iconSmall")
        set_icon(self.dismiss_button, "close", "text", 16)
        self.dismiss_button.setFixedSize(28, 28)
        self.dismiss_button.setToolTip("Dismiss the tip")
        self.dismiss_button.setAccessibleName("Dismiss the tip")
        self.dismiss_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # typing keeps the focus
        self.dismiss_button.clicked.connect(self.dismiss)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 4, 6)
        layout.setSpacing(8)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.dismiss_button, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def show_tip(self, tip: Tip) -> None:
        self.tip = tip
        self.label.setText(tip.message())
        self.setAccessibleDescription(tip.message())
        self.show()

    @Slot()
    def dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()


def offer_tip(banner: TipBanner, prefs: AppSettings | None, tip: Tip) -> bool:
    """Show ``tip`` in ``banner`` if the student has not seen it yet; True if shown."""
    if prefs is None or prefs.tip_seen(tip.name):
        return False
    banner.show_tip(tip)
    prefs.set_tip_seen(tip.name)
    return True
