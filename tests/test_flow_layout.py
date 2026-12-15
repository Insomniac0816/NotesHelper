"""The flow layout (ui/flow_layout.py): wrapping, and shared item widths."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from notes_helper.ui.flow_layout import FlowLayout


@dataclass
class Grid:
    host: QWidget  # kept, so the items are not deleted with it
    flow: FlowLayout
    items: list[QWidget]

    def place(self, width: int) -> list[QRect]:
        self.flow.setGeometry(QRect(0, 0, width, self.flow.heightForWidth(width)))
        return [item.geometry() for item in self.items]


def _grid(qtbot: QtBot, count: int, item_width: tuple[int, int] | None) -> Grid:
    host = QWidget()
    qtbot.addWidget(host)
    flow = FlowLayout(host, spacing=20, item_width=item_width)
    least, most = item_width or (100, 100)
    items = []
    for _ in range(count):
        item = QWidget(host)
        item.setMinimumWidth(least)
        item.setMaximumWidth(most)
        item.setFixedHeight(50)
        flow.addWidget(item)
        items.append(item)
    return Grid(host, flow, items)


def test_items_keep_their_size_and_wrap(qtbot: QtBot) -> None:
    grid = _grid(qtbot, 3, None)
    assert grid.flow.item_width_for(250) is None
    boxes = grid.place(250)  # two of 100 and a gap of 20 fit; the third wraps
    assert [b.size() for b in boxes] == [QSize(100, 50)] * 3
    assert [(b.x(), b.y()) for b in boxes] == [(0, 0), (120, 0), (0, 70)]
    assert grid.flow.heightForWidth(250) == 120


@pytest.mark.parametrize(
    ("width", "columns", "item"),
    [
        (1304, 4, 311),  # four at 280 fit (1180), so they share the room: 311 each
        (1144, 3, 334),  # three fit at 280, but 368 each is more than the most: 334
        (590, 2, 285),  # two of at least 280
        (200, 1, 280),  # narrower than one item: never below the least
    ],
)
def test_items_share_the_row_between_least_and_most(
    qtbot: QtBot, width: int, columns: int, item: int
) -> None:
    grid = _grid(qtbot, 5, (280, 334))
    assert grid.flow.columns(width) == columns
    assert grid.flow.item_width_for(width) == item
    boxes = grid.place(width)
    assert all(b.width() == item for b in boxes)
    assert len([b for b in boxes if b.y() == 0]) == columns
    assert grid.flow.minimumSize().width() == 280
