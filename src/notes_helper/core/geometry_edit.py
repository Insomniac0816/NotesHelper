"""The undo history of the diagram pop-up (task 9.25). No Qt.

Each change is a step; changes with the same ``key`` right after each other (typing one label,
dragging one point) are one, and a drag stays one step however long it is held (``held``).
Insert or Update then makes one undo step of the note.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Final

from notes_helper.core.geometry import Diagram

PAUSE: Final = 1.5  # seconds without a change end a step
MAX_STEPS: Final = 500


class DiagramSession:
    def __init__(self, diagram: Diagram, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._diagram = diagram
        self._undo: list[Diagram] = []
        self._redo: list[Diagram] = []
        self._key: str | None = None  # of the last step, while it can still grow
        self._last = 0.0

    @property
    def diagram(self) -> Diagram:
        return self._diagram

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def change(self, diagram: Diagram, key: str | None = None, *, held: bool = False) -> bool:
        """The diagram is now ``diagram``. False if it was already. ``held``: the mouse button
        or the picked-up point is still held, so a pause does not end the step."""
        if diagram == self._diagram:
            return False
        now = self._clock()
        grows = key is not None and key == self._key and (held or now - self._last < PAUSE)
        if not grows:
            self._undo.append(self._diagram)
            del self._undo[:-MAX_STEPS]
        elif self._undo and self._undo[-1] == diagram:
            self._undo.pop()  # back where it started: nothing to undo
            key = None
        self._redo.clear()
        self._diagram = diagram
        self._key, self._last = key, now
        return True

    def end_step(self) -> None:
        """The next change starts a step of its own."""
        self._key = None

    def undo(self) -> bool:
        return self._go(self._undo, self._redo)

    def redo(self) -> bool:
        return self._go(self._redo, self._undo)

    def _go(self, source: list[Diagram], other: list[Diagram]) -> bool:
        if not source:
            return False
        other.append(self._diagram)
        self._diagram = source.pop()
        self._key = None
        return True
