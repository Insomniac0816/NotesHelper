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
from notes_helper.ui.reader.note_nav import NavButton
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
    "Tip: {help}, or Help > Editing guide at the bottom left, opens the editing guide. "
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


class NoticeBar(QFrame):
    """A slim strip with a message and a button to dismiss it. Hidden until
    ``show_text()``. It never takes the focus."""

    dismissed = Signal()

    def __init__(self, name: str, dismiss_tip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.label = QLabel()
        self.label.setObjectName("tipText")
        self.label.setWordWrap(True)
        self.dismiss_button = QToolButton()
        self.dismiss_button.setProperty("role", "iconSmall")
        set_icon(self.dismiss_button, "close", "text", 16)
        self.dismiss_button.setFixedSize(28, 28)
        self.dismiss_button.setToolTip(dismiss_tip)
        self.dismiss_button.setAccessibleName(dismiss_tip)
        self.dismiss_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # typing keeps the focus
        self.dismiss_button.clicked.connect(self.dismiss)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 4, 6)
        layout.setSpacing(8)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.dismiss_button, 0, Qt.AlignmentFlag.AlignTop)
        self.hide()

    def add_button(self, text: str) -> NavButton:
        """A button for what the message offers, before the one that dismisses it. Tab
        reaches it, and Enter presses it as Space does."""
        button = NavButton(text)
        button.setObjectName("noticeButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)
        layout.insertWidget(1, button)
        return button

    def show_text(self, text: str) -> None:
        self.label.setText(text)
        self.setAccessibleDescription(text)
        motion.fade_in(self)  # task 7.8

    @Slot()
    def dismiss(self) -> None:
        motion.fade_out(self)
        self.dismissed.emit()


class TipBanner(NoticeBar):
    """A one-time tip. Hidden until ``show_tip()``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("tipBanner", "Dismiss the tip", parent)
        self.tip: Tip | None = None

    def show_tip(self, tip: Tip) -> None:
        self.tip = tip
        self.show_text(tip.message())


def left_out_notice(count: int, *, crop: bool = True) -> str:
    """What an import saved with no review left out, and how to get it back: with the crop tool
    (``crop``), or from the PowerPoint or Word file itself."""
    items = "1 item was" if count == 1 else f"{count} items were"
    if crop:
        back = f"Crop it from the original PDF ({tip_keys('pdf_crop')})."
    else:
        back = "Copy it from the original file: ⋮, then Open original."
    return (
        f"{items} left out of this import, such as page numbers, headers and decorations. "
        f"Something missing? {back}"
    )


def read_notice(read: int, pages: int) -> str:
    """That an import's text, on ``read`` of its ``pages``, was read from pictures (OCR)."""
    if read >= pages:
        return "Read from pictures, so check it against the original PDF."
    if read == 1:
        return "1 page was read from a picture, so check it against the original PDF."
    return f"{read} pages were read from pictures, so check them against the original PDF."


class LeftOutBanner(NoticeBar):
    """What to know about a note just imported, at the top of it: that its text was read
    from pictures, and what the import left out if there was no review."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("leftOutBanner", "Dismiss the message", parent)

    def show_import(self, left_out: int, read: int, pages: int, *, crop: bool = True) -> None:
        """Nothing to say (0 and 0): not shown."""
        parts = [read_notice(read, pages)] if read else []
        if left_out:
            parts.append(left_out_notice(left_out, crop=crop))
        if parts:
            self.show_text(" ".join(parts))


def offer_tip(banner: TipBanner, prefs: AppSettings | None, tip: Tip) -> bool:
    """Show ``tip`` in ``banner`` if the student has not seen it yet; True if shown."""
    if prefs is None or prefs.tip_seen(tip.name):
        return False
    banner.show_tip(tip)
    prefs.set_tip_seen(tip.name)
    return True
