"""The left rail from the mockup: the app logo, Notebooks at the top, Settings at the bottom."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import QButtonGroup, QFrame, QLabel, QToolButton, QVBoxLayout, QWidget

from notes_helper.ui.icons import icon, logo
from notes_helper.ui.theme import current_tokens

RAIL_WIDTH: Final = 96
NOTEBOOKS: Final = "notebooks"
SETTINGS: Final = "settings"


class _RailItem(QWidget):
    """An icon in a pill with its label below. The pill is the button."""

    def __init__(self, key: str, icon_name: str, label: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.key = key
        self._icon_name = icon_name
        self.button = QToolButton()
        self.button.setProperty("role", "railItem")
        self.button.setCheckable(True)
        self.button.setIconSize(QSize(24, 24))
        self.button.setToolTip(label)
        self.button.setAccessibleName(label)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.label = QLabel(label)
        self.label.setProperty("role", "railLabel")
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.button.toggled.connect(self._restyle)
        self._restyle(False)

    @Slot(bool)
    def _restyle(self, checked: bool) -> None:
        tokens = current_tokens()
        self.button.setIcon(icon(self._icon_name, tokens.accent if checked else tokens.text_muted))
        self.label.setProperty("current", checked)
        self.label.style().unpolish(self.label)
        self.label.style().polish(self.label)


class SideRail(QFrame):
    """``selected(key)`` fires when the student picks Notebooks or Settings."""

    selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sideRail")
        self.setFixedWidth(RAIL_WIDTH)
        logo_label = QLabel()
        logo_label.setPixmap(logo(60))
        logo_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        logo_label.setAccessibleName("Notes Helper")
        self._items = {
            NOTEBOOKS: _RailItem(NOTEBOOKS, "home", "Notebooks"),
            SETTINGS: _RailItem(SETTINGS, "settings", "Settings"),
        }
        group = QButtonGroup(self)
        group.setExclusive(True)
        for item in self._items.values():
            group.addButton(item.button)
            item.button.clicked.connect(lambda _=False, key=item.key: self.selected.emit(key))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 18, 0, 24)
        layout.setSpacing(0)
        layout.addWidget(logo_label)
        layout.addSpacing(26)
        layout.addWidget(self._items[NOTEBOOKS])
        layout.addStretch()
        layout.addWidget(self._items[SETTINGS])
        self.set_current(NOTEBOOKS)

    def button(self, key: str) -> QToolButton:
        return self._items[key].button

    def set_current(self, key: str) -> None:
        """Highlight ``key`` without emitting ``selected``."""
        self._items[key].button.setChecked(True)
