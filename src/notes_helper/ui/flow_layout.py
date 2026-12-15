"""A layout that places items left to right and wraps them onto new rows.

Items keep their size hint, unless the layout is given ``item_width=(least, most)``: then
every item gets the same width, between the two, so that as many fit on a row as can at
``least`` and they share the row's spare width (the Notebooks grid, so four cards fit
where three full-size ones would leave a gap). Their height stays their size hint's.
"""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget


class FlowLayout(QLayout):
    def __init__(
        self,
        parent: QWidget | None = None,
        spacing: int = 20,
        *,
        item_width: tuple[int, int] | None = None,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self._item_width = item_width
        self.setContentsMargins(QMargins(0, 0, 0, 0))

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 (Qt name)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 (Qt name)
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 (Qt name)
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 (Qt name)
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt name)
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 (Qt name)
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 (Qt name)
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        if self._item_width is not None and self._items:
            size.setWidth(self._item_width[0])
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def columns(self, width: int) -> int:
        """How many items fit on one row of ``width`` (at least one)."""
        if not self._items:
            return 1
        if self._item_width is not None:
            item = self._item_width[0]
        else:
            item = self._items[0].sizeHint().width()
        margins = self.contentsMargins()
        room = width - margins.left() - margins.right()
        return max(1, (room + self._spacing) // (item + self._spacing))

    def item_width_for(self, width: int) -> int | None:
        """The width every item gets on rows of ``width`` (with ``item_width`` set), else
        None: items keep their own."""
        if self._item_width is None:
            return None
        least, most = self._item_width
        margins = self.contentsMargins()
        room = width - margins.left() - margins.right()
        count = self.columns(width)
        return max(least, min(most, (room - (count - 1) * self._spacing) // count))

    def _place(self, rect: QRect, *, move: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, row_height = area.x(), area.y(), 0
        shared = self.item_width_for(rect.width())
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if shared is not None:
                hint.setWidth(shared)
            if x > area.x() and x + hint.width() > area.right() + 1:
                x = area.x()
                y += row_height + self._spacing
                row_height = 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            row_height = max(row_height, hint.height())
        return y + row_height - rect.y() + margins.bottom()
