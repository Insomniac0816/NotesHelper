"""The undo history of the chart pop-up (task 9.21). No Qt.

Each change is a step; changes with the same ``key`` right after each other (typing in one
cell) are one. Insert or Update then makes one undo step of the note.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Final

from notes_helper.core.chart import Chart

PAUSE: Final = 1.5  # seconds without a change end a step
MAX_STEPS: Final = 500


class ChartSession:
    def __init__(self, chart: Chart, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._chart = chart
        self._undo: list[Chart] = []
        self._redo: list[Chart] = []
        self._key: str | None = None  # of the last step, while it can still grow
        self._last = 0.0

    @property
    def chart(self) -> Chart:
        return self._chart

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def change(self, chart: Chart, key: str | None = None) -> bool:
        """The chart is now ``chart``. False if it was already."""
        if chart == self._chart:
            return False
        now = self._clock()
        grows = key is not None and key == self._key and now - self._last < PAUSE
        if not grows:
            self._undo.append(self._chart)
            del self._undo[:-MAX_STEPS]
        self._redo.clear()
        self._chart = chart
        self._key, self._last = key, now
        return True

    def undo(self) -> bool:
        return self._go(self._undo, self._redo)

    def redo(self) -> bool:
        return self._go(self._redo, self._undo)

    def _go(self, source: list[Chart], other: list[Chart]) -> bool:
        if not source:
            return False
        other.append(self._chart)
        self._chart = source.pop()
        self._key = None
        return True


def changed_cell(before: Chart, after: Chart) -> tuple[int, int] | None:
    """The first cell that differs, where the cursor goes after undo; None if none does, or if
    rows or columns came or went."""
    if (before.row_count, before.column_count) != (after.row_count, after.column_count):
        return None
    for r, c, text in after.table.cells():
        if before.table.cell(r, c) != text:
            return r, c
    return None
