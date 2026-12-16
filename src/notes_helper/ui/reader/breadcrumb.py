"""The breadcrumb bar of a hoisted note (task 6.2, ``docs/design/Reader — Hoisted.svg``).

Above the page while a branch is hoisted: the note's title, then the hoisted node's
ancestors, then the node itself, separated by ``SEPARATOR``. The title shows the whole
note again; an ancestor hoists there (``crumb_chosen``: a node id, or None for the whole note). The
last crumb is where the student is, so it is plain text. Long texts are shortened.
Every crumb is a button, so Tab and Space reach them as well as a click.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from notes_helper.core.model import Node
from notes_helper.core.table import node_text

CRUMB_MAX: Final = 32  # characters of a crumb's text before "…"
SEPARATOR: Final = chr(0x203A)  # a single right-pointing angle quotation mark
EMPTY_TEXT: Final = "(empty)"
WHOLE_NOTE_TIP: Final = "Leave focus mode: show the whole note"


def crumb_text(text: str) -> str:
    """A node's text as a crumb: one line, shortened with "…"."""
    line = " ".join(text.split()) or EMPTY_TEXT
    return line if len(line) <= CRUMB_MAX else line[: CRUMB_MAX - 1].rstrip() + "…"


class HoistBar(QFrame):
    crumb_chosen = Signal(object)  # node id to hoist, or None for the whole note

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("hoistBar")
        self.setAccessibleName("Focus mode")
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(12, 4, 12, 4)
        self._row.setSpacing(4)
        self.crumbs: list[QPushButton] = []  # the title, then each ancestor
        self.current_label = QLabel()
        self.current_label.setObjectName("hoistCurrent")

    def set_path(self, title: str, path: Sequence[Node]) -> None:
        """Show the note's ``title`` and ``path`` (top first, the hoisted node last);
        hidden for an empty path (nothing hoisted)."""
        while self._row.count():
            item = self._row.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None and widget is not self.current_label:
                widget.deleteLater()
        self.crumbs = []
        self.setVisible(bool(path))
        if not path:
            return
        self._add_crumb(crumb_text(title), None, WHOLE_NOTE_TIP)
        for node in path[:-1]:
            self._add_separator()
            self._add_crumb(crumb_text(node_text(node)), node.id, "Focus here")
        self._add_separator()
        self.current_label.setText(crumb_text(node_text(path[-1])))
        self.current_label.setToolTip(node_text(path[-1]))
        self._row.addWidget(self.current_label)
        self._row.addStretch(1)

    def _add_crumb(self, text: str, node_id: int | None, tip: str) -> None:
        button = QPushButton(text)
        button.setObjectName("hoistCrumb")
        button.setFlat(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tip)
        button.clicked.connect(lambda: self.crumb_chosen.emit(node_id))
        self._row.addWidget(button)
        self.crumbs.append(button)

    def _add_separator(self) -> None:
        separator = QLabel(SEPARATOR)
        separator.setObjectName("hoistSeparator")
        separator.setProperty("role", "muted")
        self._row.addWidget(separator)
