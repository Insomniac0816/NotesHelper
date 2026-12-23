"""How many rows are selected (task 8.30), as in ``docs/design/Reader — One-row edit bar.svg``:
a small pill over the bottom centre of the note, only for two or more rows. It takes no room,
so neither the edit bar nor the note moves, and clicks go through it."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QLabel, QWidget

FROM: Final = 2  # one selected row is plain to see
BOTTOM_GAP: Final = 18


def selected_text(count: int) -> str:
    return f"{count:,} selected"


class SelectionCount(QLabel):
    def __init__(self, over: QWidget) -> None:
        super().__init__(over)
        self.setObjectName("selectedCount")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._over = over
        over.installEventFilter(self)
        self.hide()

    def show_count(self, count: int) -> None:
        """Say how many rows are selected; with fewer than two there is no pill."""
        if count < FROM:
            self.hide()
            return
        self.setText(selected_text(count))
        self.setAccessibleName(self.text())
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        self.adjustSize()
        area = self._over.rect()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - BOTTOM_GAP)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._over and event.type() is QEvent.Type.Resize:
            self._place()
        return super().eventFilter(watched, event)
