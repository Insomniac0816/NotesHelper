"""Help > Keyboard shortcuts (task 5.3): the whole shortcut table in a pop-up, grouped
as on the Settings screen's Shortcuts page (``docs/design/Help — Keyboard shortcuts.svg``).

It is built from ``ui.shortcuts`` when opened, so it shows the keys in use, recorded ones
included. Escape or the close button closes it.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.overlay import Popup
from notes_helper.ui.settings.controls import KeyCaps
from notes_helper.ui.shortcuts import SHORTCUTS, Group, is_mac, shown_forms
from notes_helper.ui.themed import set_icon

TITLE: Final = "Keyboard shortcuts"
INTRO: Final = "Change them in Settings > Shortcuts."
# The groups in each column; Editing is the longest, so it has a column to itself.
COLUMNS: Final = (
    (
        Group.GENERAL,
        Group.LIBRARY,
        Group.READING,
        Group.SEARCH,
        Group.PDF,
        Group.WORKSHOP,
    ),
    (Group.EDITING,),
)


def intro_text(*, mac: bool | None = None) -> str:
    mac = is_mac() if mac is None else mac
    return INTRO + (" ⌘ is the Command key." if mac else "")


class ShortcutsPopup(Popup):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("shortcutsPopup")
        self.key_caps: dict[str, KeyCaps] = {}  # by shortcut name
        title = QLabel(TITLE)
        title.setProperty("role", "popupTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        set_icon(self.close_button, "close", "text", 18)
        self.close_button.setFixedSize(36, 36)
        self.close_button.setToolTip("Close")
        self.close_button.setAccessibleName("Close")
        self.close_button.clicked.connect(self.reject)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)
        intro = QLabel(intro_text())
        intro.setProperty("role", "muted")

        body = QWidget()
        body.setObjectName("shortcutsBody")
        columns = QHBoxLayout(body)
        columns.setContentsMargins(0, 0, 8, 0)
        columns.setSpacing(40)
        for groups in COLUMNS:
            column = QVBoxLayout()
            column.setSpacing(18)
            for group in groups:
                column.addLayout(self._group(group))
            column.addStretch(1)
            columns.addLayout(column, 1)
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("shortcutsScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 20, 24)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addWidget(intro)
        layout.addSpacing(10)
        layout.addWidget(self.scroll_area, 1)

    def _group(self, group: Group) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(8)
        heading = QLabel(group.value.upper())
        heading.setObjectName("helpGroupTitle")
        box.addWidget(heading)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for row, item in enumerate(s for s in SHORTCUTS if s.group is group):
            label = QLabel(item.label)
            label.setToolTip(item.description)
            caps = KeyCaps(shown_forms(item))
            self.key_caps[item.name] = caps
            grid.addWidget(label, row, 0)
            grid.addWidget(caps, row, 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(0, 1)
        box.addLayout(grid)
        return box

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(900, 680).boundedTo(window - QSize(48, 48))

    def initial_focus(self) -> QWidget:
        return self.close_button
