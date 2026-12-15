"""The three-dot (⋮) menu shared by notebook cards and the reader's sidebar notes.

A small pop-up window listing actions, a red one last under a separator. An action with a
``checked`` state is a toggle: a check mark in the accent colour while on. Arrow keys or Tab
move, Enter or Space picks, Escape or a click outside closes. ``chosen(action)`` fires
with the picked action's key after the menu has closed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QKeyEvent
from PySide6.QtWidgets import QApplication, QFrame, QPushButton, QVBoxLayout, QWidget

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens


@dataclass(frozen=True)
class MenuAction:
    key: str  # what ``chosen`` sends
    icon: str
    label: str
    danger: bool = False  # red, after a separator
    checked: bool | None = None  # a toggle, on or off; None: a plain action


class MoreMenu(QFrame):
    chosen = Signal(str)
    closed = Signal()

    def __init__(self, actions: Sequence[MenuAction], parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("cardMenuPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        tokens = current_tokens()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        for action in actions:
            if action.danger:
                line = QFrame()
                line.setProperty("role", "separator")
                layout.addSpacing(3)
                layout.addWidget(line)
                layout.addSpacing(3)
            colour = tokens.danger if action.danger else tokens.text_muted
            name = action.icon
            if action.checked:
                name, colour = "check", tokens.accent
            button = QPushButton(icon(name, colour, 18), action.label)
            button.setProperty("role", "menuItemDanger" if action.danger else "menuItem")
            if action.checked is not None:
                button.setCheckable(True)
                button.setChecked(action.checked)
            button.setIconSize(QSize(18, 18))
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, key=action.key: self._choose(key))
            layout.addWidget(button)
            self.buttons[action.key] = button
        self.setMinimumWidth(200)

    def popup_at(self, point: QPoint) -> None:
        """Show with the top-left corner at global ``point``, kept on screen; the first
        action has the focus."""
        self.adjustSize()
        rect = QRect(point, self.sizeHint())
        screen = QApplication.screenAt(point)
        if screen is not None:
            room = screen.availableGeometry()
            rect.moveRight(min(rect.right(), room.right()))
            rect.moveBottom(min(rect.bottom(), room.bottom()))
        self.move(rect.topLeft())
        self.show()
        first = next(iter(self.buttons.values()), None)
        if first is not None:
            first.setFocus(Qt.FocusReason.PopupFocusReason)

    def _choose(self, key: str) -> None:
        self.close()
        self.chosen.emit(key)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        order = list(self.buttons.values())
        focused = QApplication.focusWidget()
        index = order.index(focused) if focused in order else -1
        key = event.key()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Tab):
            order[(index + 1) % len(order)].setFocus()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Backtab):
            order[(index - 1) % len(order)].setFocus()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and index >= 0:
            order[index].click()
        elif key == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        self.closed.emit()
        super().closeEvent(event)
