"""The banner at the top of the Getting started notebook (task 7.9, ``docs/design/
Notebooks — Card colour and practice banner.svg``): it says the notebook is for practice
and that changes are cleared when it is left.

It cannot be dismissed for good (the guide starts clean each time), and it is not a node:
it is not exported, searched, selected or focused. ``action_row`` is a row at its right end,
kept for task 7.10's copy button.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

TITLE: Final = "Practice notebook"
MESSAGE: Final = (
    "Try anything here. Your changes are cleared when you leave, and it starts clean next time."
)


class PracticeBanner(QFrame):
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
        self.action_row = QHBoxLayout()  # task 7.10's copy button goes here
        self.action_row.setContentsMargins(0, 0, 0, 0)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(texts, 1)
        layout.addLayout(self.action_row)
        self._restyle()
        theme_signal().changed.connect(self._restyle)

    def _restyle(self) -> None:
        self.icon_label.setPixmap(icon("info", current_tokens().accent, 20).pixmap(20, 20))
