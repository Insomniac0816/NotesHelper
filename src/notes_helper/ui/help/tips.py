"""One-time tips (task 5.3): each shows once, can be dismissed, and is remembered with
the other settings (``AppSettings.tip_seen``). Show tips again (Help menu, Settings) makes
them all show once more, and says where they will (``tips_again_text``); with no tip seen
yet there is nothing to show again, so both are disabled (``AppSettings.seen_tips``).

A tip counts as seen as soon as it shows, so it does not come back even if the student
leaves it without dismissing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

from notes_helper.ui import motion
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.themed import set_icon


@dataclass(frozen=True)
class Tip:
    name: str
    text: str  # may hold {help}: the keys of Help
    where: str  # when it shows, for "Show tips again": "when you edit a note"

    def message(self) -> str:
        return self.text.format(help=tip_keys("help"))


REVIEW_TIP: Final = Tip(
    "review_restore",
    "Tip: items left out are kept, not deleted. Restore brings one back into the note.",
    "when you review an imported PDF",
)
EDIT_TIP: Final = Tip(
    "editing_guide",
    "Tip: the ? at the end of this bar, or {help}, opens the editing guide. "
    "It stays open beside the note while you type.",
    "when you edit a note",
)
TIPS: Final = (REVIEW_TIP, EDIT_TIP)
ALL_TIPS_ON_TEXT: Final = "Every tip will show the next time it applies."


def tips_again_text() -> str:
    """What Show tips again just did: "Tips will show again: when you edit a note and
    when you review an imported PDF."."""
    places = [tip.where for tip in sorted(TIPS, key=lambda tip: tip.where)]
    joined = places[0] if len(places) == 1 else ", ".join(places[:-1]) + " and " + places[-1]
    return f"Tips will show again: {joined}."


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
        motion.fade_in(self)  # task 7.8

    @Slot()
    def dismiss(self) -> None:
        motion.fade_out(self)
        self.dismissed.emit()


def offer_tip(banner: TipBanner, prefs: AppSettings | None, tip: Tip) -> bool:
    """Show ``tip`` in ``banner`` if the student has not seen it yet; True if shown."""
    if prefs is None or prefs.tip_seen(tip.name):
        return False
    banner.show_tip(tip)
    prefs.set_tip_seen(tip.name)
    return True
