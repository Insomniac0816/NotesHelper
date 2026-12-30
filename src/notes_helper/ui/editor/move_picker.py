"""The "Move under…" picker (task 4.4): pick the parent the selection moves under.

A pop-up over the window (``show_popup``) with a search field above the list of parents
the selection can move under (``core.toolbar.move_targets``), indented as in the note.
Typing filters the list; Up and Down (or Page Up and Page Down) move through it while the
search field keeps the focus; Enter, a double-click or Move picks the highlighted parent;
Escape or Cancel closes it. ``chosen_id`` says which parent was picked once ``accepted``
fires.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QFont, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import NodeType
from notes_helper.core.toolbar import MoveTarget, filter_targets
from notes_helper.ui.overlay import Popup

TITLE: Final = "Move under…"
SEARCH_PLACEHOLDER: Final = "Search for a parent…"
NO_MATCH_TEXT: Final = "No parent matches the search."
INDENT: Final = "\u2003\u2003"  # two em spaces per level
_LIST_KEYS: Final = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
_BOLD_TYPES: Final = (NodeType.CHAPTER, NodeType.HEADING)


def message_text(count: int) -> str:
    if count == 1:
        moved = "The selected node and everything under it"
    else:
        moved = f"The {count:,} selected nodes and everything under them"
    return f"{moved} go to the end of the parent you pick."


class MovePickerPopup(Popup):
    def __init__(
        self, targets: Sequence[MoveTarget], count: int, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movePicker")
        self._targets = list(targets)
        self._chosen: int | None = None

        title = QLabel(TITLE)
        title.setProperty("role", "popupTitle")
        message = QLabel(message_text(count))
        message.setWordWrap(True)
        message.setProperty("role", "muted")
        self.search = QLineEdit()
        self.search.setObjectName("movePickerSearch")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setAccessibleName("Search for a parent")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        self.list = QListWidget()
        self.list.setObjectName("movePickerList")
        self.list.setAccessibleName("Parents")
        self.list.setUniformItemSizes(True)
        self.list.itemDoubleClicked.connect(lambda _item: self.enter_pressed())
        self.list.currentItemChanged.connect(lambda *_: self._update_button())
        self.empty_label = QLabel(NO_MATCH_TEXT)
        self.empty_label.setProperty("role", "muted")
        self.empty_label.hide()
        self.move_button = QPushButton("Move")
        self.move_button.setProperty("role", "primary")
        self.move_button.clicked.connect(self.enter_pressed)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.move_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(message)
        layout.addSpacing(4)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty_label)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        self._filter("")

    @property
    def chosen_id(self) -> int | None:
        """The parent picked with Enter, a double-click or Move; None until then."""
        return self._chosen

    def shown_ids(self) -> list[int]:
        """The parents in the list, after filtering, top to bottom."""
        return [self._node_id(self.list.item(i)) for i in range(self.list.count())]

    def current_id(self) -> int | None:
        item = self.list.currentItem()
        return None if item is None else self._node_id(item)

    @staticmethod
    def _node_id(item: QListWidgetItem) -> int:
        node_id = item.data(Qt.ItemDataRole.UserRole)
        assert isinstance(node_id, int)
        return node_id

    def _filter(self, query: str) -> None:
        self.list.clear()
        for target in filter_targets(self._targets, query):
            item = QListWidgetItem(INDENT * target.depth + target.text)
            item.setData(Qt.ItemDataRole.UserRole, target.node_id)
            item.setToolTip(target.text)
            if target.type in _BOLD_TYPES:
                font = QFont(self.list.font())
                font.setBold(True)
                item.setFont(font)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(self.list.count()))
        self.empty_label.setVisible(not self.list.count())
        self._update_button()

    def _update_button(self) -> None:
        self.move_button.setEnabled(self.list.currentItem() is not None)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Arrow keys in the search field move through the list, so typing and picking
        # need no Tab in between.
        if (
            watched is self.search
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in _LIST_KEYS
        ):
            QApplication.sendEvent(self.list, event)
            return True
        return super().eventFilter(watched, event)

    def enter_pressed(self) -> None:
        """Pick the highlighted parent, if there is one."""
        node_id = self.current_id()
        if node_id is not None and not self.finished:
            self._chosen = node_id
            self.accept()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(520, 480).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.search
