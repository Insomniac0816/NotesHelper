"""The edit bar's one row of tools (task 8.30), as in
``docs/design/Reader — One-row edit bar.svg``.

The tools stand in groups, left to right, in one order that never changes and always the
same distance apart. When the row is too narrow, the tools in ``first`` leave it before the
others: each of them can always be reached another way. Then whole groups leave from the
right. As soon as any tool is hidden, "more" (⋯) shows at the right end and lists it, so no
tool ever seems to be gone.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Final

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import QFrame, QSizePolicy, QToolButton, QWidget

SPACE: Final = 4  # between two tools, and between a tool and a divider


def _divider(parent: QWidget) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("toolbarDivider")
    line.setFixedSize(1, 22)
    return line


def _size(tool: QWidget) -> QSize:
    """The size ``tool`` takes: its hint, within the sizes it was fixed at."""
    return tool.sizeHint().expandedTo(tool.minimumSize()).boundedTo(tool.maximumSize())


class ToolRow(QWidget):
    """``groups`` of tools and the ``more`` button, laid out by hand: which tools show
    depends on the width, which Qt's own layouts cannot do without moving them."""

    def __init__(
        self,
        groups: Sequence[Sequence[QToolButton]],
        first: Sequence[Collection[QToolButton]],
        more: QToolButton,
    ) -> None:
        super().__init__()
        self.setObjectName("toolRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.groups = tuple(tuple(group) for group in groups)
        self.more = more
        # What is hidden at each step, from the widest row to the narrowest.
        self._steps: list[frozenset[QToolButton]] = [frozenset()]
        for tools in (*first, *reversed(self.groups[1:])):
            hidden = self._steps[-1] | frozenset(tools)
            if hidden != self._steps[-1]:
                self._steps.append(hidden)
        self._step = 0
        self._dividers = [_divider(self) for _ in self.groups[1:]]  # before each but the first
        for tool in (*self.tools(), more):
            tool.setParent(self)
        more.hide()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def tools(self) -> list[QToolButton]:
        """Every tool, in the row's order, shown or not."""
        return [tool for group in self.groups for tool in group]

    def hidden_tools(self) -> frozenset[QToolButton]:
        return self._steps[self._step]

    # Sizes

    def _height(self) -> int:
        return max(_size(tool).height() for tool in (*self.tools(), self.more))

    def _width_at(self, step: int) -> int:
        """The width the row needs at ``step``, with "more" if it shows then."""
        hidden = self._steps[step]
        widths: list[int] = []
        for index, group in enumerate(self.groups):
            shown = [_size(tool).width() for tool in group if tool not in hidden]
            if index and shown:
                widths.append(self._dividers[index - 1].width())
            widths += shown
        if hidden:
            widths.append(_size(self.more).width())
        return sum(widths) + SPACE * (len(widths) - 1)

    def spare(self) -> int:
        """The px left over at the width the row has now (for tests)."""
        return self.width() - self._width_at(self._step)

    def sizeHint(self) -> QSize:
        return QSize(self._width_at(0), self._height())

    def minimumSizeHint(self) -> QSize:
        return QSize(self._width_at(len(self._steps) - 1), self._height())

    # Placing

    def _put(self, widget: QWidget, x: int) -> int:
        """``widget`` at ``x``, in the middle of the row's height. Where the next one goes."""
        size = _size(widget)
        top = round((self.height() - size.height()) / 2)
        widget.setGeometry(x, top, size.width(), size.height())
        return x + size.width() + SPACE

    def _place(self) -> None:
        last = len(self._steps) - 1
        step = 0
        while step < last and self._width_at(step) > self.width():
            step += 1
        self._step = step
        hidden = self._steps[step]
        x = 0
        for index, group in enumerate(self.groups):
            shown = [tool for tool in group if tool not in hidden]
            if index:
                line = self._dividers[index - 1]
                line.setVisible(bool(shown))
                if shown:
                    x = self._put(line, x)
            for tool in group:
                tool.setVisible(tool not in hidden)
                if tool not in hidden:
                    x = self._put(tool, x)
        self._put(self.more, self.width() - _size(self.more).width())
        self.more.setVisible(bool(hidden))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._place()

    def event(self, event: QEvent) -> bool:
        if event.type() is QEvent.Type.LayoutRequest:  # a tool's own size changed
            self.updateGeometry()
            self._place()
        return super().event(event)
