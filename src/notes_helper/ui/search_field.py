"""A search bar (task 3.1, shared by Settings since task 6.15): Enter asks for the next
match, Shift+Enter for the previous one, and Escape clears the search. ``SearchBar`` (task
8.27, shared by Settings since task 9.18) also holds the match count and its buttons."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QKeyEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QWidget,
)

from notes_helper.ui.shortcuts import set_tip
from notes_helper.ui.themed import CLEAR_ACTION, set_icon

TYPING_ROOM: Final = 190  # with less left for the text, "1 of 8" becomes "1/8"
STEP_SIZE: Final = 26  # Previous and Next match
TAIL_MARGIN: Final = 10  # after Next match, inside the box


class SearchField(QLineEdit):
    """The reader's search bar: Enter asks for the next match, Shift+Enter for the
    previous one, and Escape clears the search."""

    next_requested = Signal()
    previous_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.previous_requested.emit()
            else:
                self.next_requested.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape and self.text():
            self.clear()
            event.accept()
            return
        super().keyPressEvent(event)


class CountLabel(QLabel):
    """A count with a shorter form for when there is little room."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self._short = ""
        self._shortened = False
        self.setProperty("role", "muted")

    def set_texts(self, full: str, short: str) -> None:
        self._full, self._short = full, short
        self.setAccessibleDescription(full)
        self._show()

    def shorten(self, short: bool) -> None:
        self._shortened = short
        self._show()

    def _show(self) -> None:
        text = self._short if self._shortened else self._full
        if text != self.text():
            self.setText(text)


class SearchBar(SearchField):
    """The search box of a note and of Settings, with ``match_count``, ``previous_button``
    and ``next_button`` inside its right end while there is a search (``set_searching``), so
    starting one moves nothing. The hint is ``hint``, or ``short_hint`` in a narrow box."""

    def __init__(self, hint: str, short_hint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hint, self._short_hint = hint, short_hint
        self.setPlaceholderText(hint)
        self._tail = QWidget(self)
        self._tail.setObjectName("searchTail")
        self._tail.setCursor(Qt.CursorShape.ArrowCursor)
        self.match_count = CountLabel()
        self.match_count.setObjectName("searchCount")
        self.match_count.setAccessibleName("Matches")
        self.previous_button = self._step_button("match_previous", "previous_match")
        self.next_button = self._step_button("match_next", "next_match")
        row = QHBoxLayout(self._tail)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(self.match_count)
        row.addSpacing(4)
        row.addWidget(self.previous_button)
        row.addWidget(self.next_button)
        self._tail.hide()
        self._clear_from_right = 0  # where Qt puts the clear button

    @staticmethod
    def _step_button(icon_name: str, action: str) -> QToolButton:
        button = QToolButton()
        button.setProperty("role", "searchStep")
        set_icon(button, icon_name, "text")
        label = "Previous match" if action == "previous_match" else "Next match"
        button.setAccessibleName(label)
        set_tip(button, action, label + " ({keys})")
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(STEP_SIZE, STEP_SIZE)
        return button

    def set_searching(self, searching: bool, full: str = "", short: str = "") -> None:
        """Show the count (``full``, or ``short`` in a narrow box) and the two buttons, or
        hide them. The keyboard goes to the box if it was on one of them."""
        self.match_count.set_texts(full, short)
        focused = QApplication.focusWidget()
        if not searching and focused is not None and self._tail.isAncestorOf(focused):
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._tail.setVisible(searching)
        self._place()

    def _clear_button(self) -> QToolButton | None:
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        action = self.findChild(QAction, CLEAR_ACTION)
        for button in self.findChildren(QToolButton, options=direct):
            if action is not None and button.defaultAction() is action:
                return button
        return None

    def _place(self) -> None:
        """The count and its buttons at the right end, the clear button before them, and the
        text before that."""
        long_fits = self.fontMetrics().horizontalAdvance(self._hint) <= self.width() - 64
        self.setPlaceholderText(self._hint if long_fits else self._short_hint)
        taken = 0
        if not self._tail.isHidden():
            self._tail.ensurePolished()
            self.match_count.shorten(False)
            if self.width() - self._tail.sizeHint().width() < TYPING_ROOM:
                self.match_count.shorten(True)
            size = self._tail.sizeHint()
            taken = size.width() + TAIL_MARGIN
            top = (self.height() - size.height()) // 2
            self._tail.setGeometry(self.width() - taken, top, size.width(), size.height())
        clear = self._clear_button()
        if clear is not None and self._clear_from_right:
            clear.move(self.width() - self._clear_from_right - taken, clear.y())
        self.setTextMargins(0, 0, taken, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)  # Qt puts the clear button at the right end
        clear = self._clear_button()
        if clear is not None:
            self._clear_from_right = self.width() - clear.x()
        self._place()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._place()
