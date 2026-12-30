"""The buttons of the graph, chart and diagram pop-ups (tasks 8.10, 9.21 and 9.25), in one place
so they stay alike."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton, QToolButton

from notes_helper.ui.themed import set_icon


def text_button(text: str, role: str | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("graphButton")
    button.setFixedHeight(40)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if role:
        button.setProperty("role", role)
    return button


def round_button(name: str, said: str, tip: str) -> QToolButton:
    """A round button with icon ``name``; ``said`` is its name for a screen reader."""
    button = QToolButton()
    button.setObjectName("graphRound")
    button.setProperty("role", "iconRound")
    button.setFixedSize(40, 40)
    button.setIconSize(QSize(20, 20))
    button.setToolTip(tip)
    button.setAccessibleName(said)
    set_icon(button, name, "text")
    return button
