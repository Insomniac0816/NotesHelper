"""The banner at the top of the Getting started notebook (task 7.9, ``docs/design/
Notebooks — Card colour and practice banner.svg``): it says the notebook is for practice
and that changes are cleared when it is left.

It cannot be dismissed for good (the guide starts clean each time), and it is not a node:
it is not exported, searched, selected or focused. ``action_row`` is a row at its right end.

Task 7.10 puts "Copy to my notebooks" in it: the guide as it is now becomes an ordinary
notebook. After a copy the message says where it went (``show_copied``) with an Open
button beside it; ``reset`` brings the first message back, each time the guide is shown.
The buttons take the focus only from Tab: a click leaves it on the note.

Task 7.14: a guide note can point to web pages (``core.guide.GUIDE_LINKS``, the LaTeX
guides). ``set_links`` shows them under the message while that note is open; a click asks
for the page (``link_requested``), which the reader opens in the browser. Nothing goes
online without the click.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.guide import GuideLink
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

TITLE: Final = "Practice notebook"
MESSAGE: Final = (
    "Try anything here. Your changes are cleared when you leave, and it starts clean next time."
)
COPY_TEXT: Final = "Copy to my notebooks"
COPY_TIP: Final = "Keep a copy of this notebook, as it is now, in your notebooks"
OPEN_TEXT: Final = "Open copy"


def copied_text(name: str) -> str:
    """The message after a copy: where it is, and that the guide still starts clean."""
    return (
        f"Copied to your notebooks as \u201c{name}\u201d. This notebook is still cleared "
        "when you leave."
    )


class PracticeBanner(QFrame):
    copy_requested = Signal()
    open_requested = Signal()
    link_requested = Signal(str)  # the URL of a link clicked

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("practiceBanner")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(TITLE)
        self.setAccessibleDescription(MESSAGE)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(22, 22)
        self.title_label = QLabel(TITLE)
        self.title_label.setObjectName("practiceTitle")
        self.message_label = QLabel(MESSAGE)
        self.message_label.setObjectName("practiceText")
        self.message_label.setWordWrap(True)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        texts.addWidget(self.title_label)
        texts.addWidget(self.message_label)
        self.links_row = QHBoxLayout()
        self.links_row.setContentsMargins(0, 4, 0, 0)
        self.links_row.setSpacing(14)
        texts.addLayout(self.links_row)
        self.link_buttons: list[QPushButton] = []
        self.open_button = QPushButton(OPEN_TEXT)
        self.open_button.setObjectName("practiceOpenButton")
        self.open_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.open_button.clicked.connect(self.open_requested)
        self.open_button.hide()
        self.copy_button = QPushButton(COPY_TEXT)
        self.copy_button.setObjectName("practiceCopyButton")
        self.copy_button.setToolTip(COPY_TIP)
        self.copy_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.copy_button.clicked.connect(self.copy_requested)
        for button in (self.open_button, self.copy_button):  # never wider than its text
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.message_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.action_row = QHBoxLayout()
        self.action_row.setContentsMargins(0, 0, 0, 0)
        self.action_row.setSpacing(8)
        self.action_row.addWidget(self.open_button)
        self.action_row.addWidget(self.copy_button)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(texts, 1)
        layout.addLayout(self.action_row)
        layout.setAlignment(self.action_row, Qt.AlignmentFlag.AlignVCenter)
        self._restyle()
        theme_signal().changed.connect(self._restyle)

    def set_links(self, links: tuple[GuideLink, ...]) -> None:
        """Show these links under the message (none: no row)."""
        for button in self.link_buttons:
            self.links_row.removeWidget(button)
            button.deleteLater()
        self.link_buttons = []
        for link in links:
            button = QPushButton(f"{link.text} \u2197")
            button.setObjectName("helpLink")
            button.setFlat(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.setToolTip(f"Opens {link.url} in your browser")
            button.setProperty("url", link.url)
            button.clicked.connect(self._link_clicked)
            self.links_row.addWidget(button)
            self.link_buttons.append(button)
        if links:
            self.links_row.addStretch(1)
        else:
            while self.links_row.count():
                self.links_row.takeAt(0)

    @Slot()
    def _link_clicked(self) -> None:
        sender = self.sender()
        if isinstance(sender, QPushButton):
            self.link_requested.emit(str(sender.property("url")))

    def _restyle(self) -> None:
        self.icon_label.setPixmap(icon("info", current_tokens().accent, 20).pixmap(20, 20))

    def show_copied(self, name: str) -> None:
        """Say the guide was copied as ``name``, with the button to open the copy."""
        self.message_label.setText(copied_text(name))
        self.setAccessibleDescription(self.message_label.text())
        self.open_button.show()

    def reset(self) -> None:
        """The banner as the guide starts: the practice message, no Open button."""
        self.message_label.setText(MESSAGE)
        self.setAccessibleDescription(MESSAGE)
        self.open_button.hide()
