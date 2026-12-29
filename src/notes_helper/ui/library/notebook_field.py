"""The import pop-up's notebook box (task 9.29): a drop-down of the notebooks that turns into
a text field, in the same place, when "New notebook…" is picked.

The field is a ``QLineEdit`` of its own over the drop-down, not Qt's editable combo box:
that one switches to an existing notebook by itself when its name is typed and Enter or Tab
pressed, or with Up, Down and the mouse wheel, and the lecture would then go into another
notebook than the student meant.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRect, Qt, Signal, Slot
from PySide6.QtGui import (
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QGridLayout, QLineEdit, QSizePolicy, QWidget

from notes_helper.ui.dropdown import ARROW_RIGHT, ARROW_SIZE, Dropdown
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

NEW_NOTEBOOK_LABEL: Final = "New notebook…"
CHOOSE_NOTEBOOK_TEXT: Final = "Choose a notebook"
ARROW_ROOM: Final = ARROW_SIZE + 2 * ARROW_RIGHT  # the end of the box that opens the list


class NameField(QLineEdit):
    """The new notebook's name, with the drop-down's arrow at its end: a click on it, or
    Down, asks for the list again."""

    list_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setTextMargins(0, 0, ARROW_ROOM - ARROW_RIGHT, 0)

    def arrow_zone(self) -> QRect:
        return QRect(self.width() - ARROW_ROOM, 0, ARROW_ROOM, self.height())

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        tokens = current_tokens()
        spot = QRect(0, 0, ARROW_SIZE, ARROW_SIZE)
        spot.moveCenter(self.arrow_zone().center())
        painter = QPainter(self)
        colour = tokens.text_muted if self.isEnabled() else tokens.border
        icon("chevron_down", colour, ARROW_SIZE).paint(painter, spot)
        painter.end()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        on_arrow = self.arrow_zone().contains(event.position().toPoint())
        self.setCursor(Qt.CursorShape.ArrowCursor if on_arrow else Qt.CursorShape.IBeamCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.arrow_zone().contains(event.position().toPoint()):
            event.accept()
            self.list_requested.emit()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            event.accept()
            if event.key() == Qt.Key.Key_Down:
                self.list_requested.emit()
            return
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()  # ``returnPressed`` was told; the pop-up must not act on it too

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.accept()  # as for Up and Down


class NotebookBox(QWidget):
    """The notebooks, then "New notebook…" (whose data is None), in ``combo``. ``name_field``
    covers it while that is picked. Side by side in one place, as Qt does not style a text
    field inside a combo box."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("importNotebook")
        self.combo = Dropdown()
        self.combo.setAccessibleName("Notebook")
        self.combo.setPlaceholderText(CHOOSE_NOTEBOOK_TEXT)
        self.name_field = NameField(self)
        self.name_field.setPlaceholderText("Name of the new notebook")
        self.name_field.setAccessibleName("Name of the new notebook")
        self.name_field.list_requested.connect(self.combo.showPopup)
        # The field takes the drop-down's height, whatever its own is.
        self.name_field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        one_place = QGridLayout(self)
        one_place.setContentsMargins(0, 0, 0, 0)
        one_place.addWidget(self.combo, 0, 0)
        one_place.addWidget(self.name_field, 0, 0)
        self.name_field.hide()
        self.combo.currentIndexChanged.connect(self.sync)
        self.combo.activated.connect(self._on_picked)

    def notebook_id(self) -> int | None:
        """The notebook picked; None with none picked, or a new one."""
        data = self.combo.currentData()
        return data if isinstance(data, int) else None

    def is_new(self) -> bool:
        return self.combo.currentIndex() >= 0 and self.notebook_id() is None

    @Slot()
    def sync(self) -> None:
        """Show the field for a new notebook, the drop-down for any other."""
        new, had_focus = self.is_new(), self.name_field.hasFocus()
        self.combo.setFocusPolicy(Qt.FocusPolicy.NoFocus if new else Qt.FocusPolicy.WheelFocus)
        self.name_field.setVisible(new)
        self.name_field.raise_()
        if had_focus and not new:
            self.combo.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _on_picked(self) -> None:
        """The student picked in the list: type the name at once, over the one filled in."""
        self.focus_box().setFocus(Qt.FocusReason.OtherFocusReason)
        if self.is_new():
            self.name_field.selectAll()

    def focus_box(self) -> QWidget:
        """The part of the box to give the keyboard to."""
        return self.name_field if self.is_new() else self.combo
