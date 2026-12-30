"""A layout that places items left to right and wraps them onto new rows.

Items keep their size hint, unless the layout is given ``item_width=(least, most)``: then
every item gets the same width, between the two, so that as many fit on a row as can at
``least`` and they share the row's spare width (the Notebooks grid, so five cards fit
where four full-size ones would leave a gap). Their height stays their size hint's.

Task 7.8: after ``slide_next()`` the next placing slides items from where they were to
their new places (Interface motion Full), as the Notebooks grid does after a search or a
sort. A widget with a ``lift_px`` attribute (a card lifted on hover) sits that many pixels
above its place.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget
from shiboken6 import isValid

from notes_helper.ui import motion

PLACED: Final = "flowPlaced"  # set on a widget once the layout has placed it


def lift_of(widget: QWidget | None) -> int:
    """How far above its place ``widget`` sits (a lifted card), in pixels."""
    value = getattr(widget, "lift_px", 0)
    return value if isinstance(value, int) else 0


def _home(widget: QWidget) -> QPoint:
    """Where ``widget``'s place is: where it is, less any lift."""
    return widget.pos() + QPoint(0, lift_of(widget))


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
        self._slide = False  # the next placing slides (task 7.8)
        self.setContentsMargins(QMargins(0, 0, 0, 0))

    def set_item_width(self, item_width: tuple[int, int]) -> None:
        """Other least and most widths, for the items' new size."""
        self._item_width = item_width
        self.place_now()

    def slide_next(self) -> None:
        """Slide the items to their places the next time they are placed (Full only):
        call before changing them, and ``place_now`` after."""
        self._slide = motion.slides()

    def place_now(self) -> None:
        """Place the items now (sliding them, after ``slide_next``)."""
        self.invalidate()
        self.activate()
        self._slide = False

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        host = self.parentWidget()
        if host is not None:
            motion.finish(host, "grid")
        slide, self._slide = self._slide, False
        widgets = [w for item in self._items if (w := item.widget()) is not None]
        before = {  # where each item placed before is now (not new ones)
            w: _home(w) for w in widgets if slide and w.isVisible() and w.property(PLACED)
        }
        self._place(rect, move=True)
        if host is None or not before:
            return
        paths = [(w, start, _home(w)) for w, start in before.items() if start != _home(w)]
        if not paths:
            return

        def step(t: float) -> None:
            for widget, start, end in paths:
                if isValid(widget):
                    x = round(motion.lerp(start.x(), end.x(), t))
                    y = round(motion.lerp(start.y(), end.y(), t))
                    widget.move(x, y - lift_of(widget))

        motion.tween(host, motion.LONG_MS, step, key="grid", name="grid slide")

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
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
                widget = item.widget()
                if widget is not None:
                    widget.setProperty(PLACED, True)
                    if lift_of(widget):
                        widget.move(x, y - lift_of(widget))
            x += hint.width() + self._spacing
            row_height = max(row_height, hint.height())
        return y + row_height - rect.y() + margins.bottom()
