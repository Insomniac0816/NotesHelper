"""The left rail: the app logo, Notebooks at the top, Settings at the bottom.

A narrow strip of icons, to leave room for reading. The names show as tooltips and
accessible names. (The mockups draw a wider rail with a label under each icon; the
student chose this narrower one.)
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import QButtonGroup, QFrame, QLabel, QToolButton, QVBoxLayout, QWidget

from notes_helper.ui.icons import icon, logo
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

RAIL_WIDTH: Final = 60
LOGO_SIZE: Final = 38
NOTEBOOKS: Final = "notebooks"
SETTINGS: Final = "settings"


class _RailButton(QToolButton):
    """An icon in a round pill; its name is the tooltip."""

    def __init__(self, key: str, icon_name: str, label: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self._icon_name = icon_name
        self.setProperty("role", "railItem")
        self.setCheckable(True)
        self.setIconSize(QSize(24, 24))
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(self._restyle)
        theme_signal().changed.connect(self._on_theme)  # a method: gone with the button
        self._restyle(False)

    @Slot()
    def _on_theme(self) -> None:
        self._restyle(self.isChecked())

    @Slot(bool)
    def _restyle(self, checked: bool) -> None:
        tokens = current_tokens()
        self.setIcon(icon(self._icon_name, tokens.accent if checked else tokens.text_muted))


class SideRail(QFrame):
    """``selected(key)`` fires when the student picks Notebooks or Settings."""

    selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sideRail")
        self.setFixedWidth(RAIL_WIDTH)
        self.logo_label = QLabel()
        self.logo_label.setPixmap(logo(LOGO_SIZE))
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.logo_label.setAccessibleName("Notes Helper")
        self._buttons = {
            NOTEBOOKS: _RailButton(NOTEBOOKS, "home", "Notebooks"),
            SETTINGS: _RailButton(SETTINGS, "settings", "Settings"),
        }
        group = QButtonGroup(self)
        group.setExclusive(True)
        for button in self._buttons.values():
            group.addButton(button)
            button.clicked.connect(lambda _=False, key=button.key: self.selected.emit(key))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 18, 0, 24)
        layout.setSpacing(0)
        layout.addWidget(self.logo_label)
        layout.addSpacing(26)
        layout.addWidget(self._buttons[NOTEBOOKS], 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        layout.addWidget(self._buttons[SETTINGS], 0, Qt.AlignmentFlag.AlignHCenter)
        self.set_current(NOTEBOOKS)

    def button(self, key: str) -> QToolButton:
        return self._buttons[key]

    def set_current(self, key: str) -> None:
        """Highlight ``key`` without emitting ``selected``."""
        self._buttons[key].setChecked(True)
