"""What the graph sketcher is editing, and its undo history (task 8.10). No Qt.

One ``GraphSession`` is behind the Lines and the LaTeX of a sketcher. Each change is an
undo step; changes with the same ``key`` right after each other (typing in one line,
dragging one slider) are one step. Moving about the plane is not a step: undo keeps the
view, unless the step itself set it (another graph opened, the axes changed).

In a note the sketcher's own steps end with Insert or Update, which is one undo step of
the note.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Final

from notes_helper.core.graph import Graph, View

PAUSE: Final = 1.5  # seconds without a change end a step
MAX_STEPS: Final = 500


@dataclass(frozen=True)
class Sketch:
    """The graph shown and, in the Workshop, the saved graph it belongs to."""

    graph: Graph = field(default_factory=Graph)
    saved_id: int | None = None


@dataclass(frozen=True)
class _Step:
    before: Sketch
    after: Sketch
    view: bool  # it set the view too
    other: bool = False  # it put another graph in place of the one before


class GraphSession:
    def __init__(
        self, sketch: Sketch | None = None, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._clock = clock
        self._sketch = sketch or Sketch()
        self._undo: list[_Step] = []
        self._redo: list[_Step] = []
        self._key: str | None = None  # of the last step, while it can still grow
        self._last = 0.0

    @property
    def sketch(self) -> Sketch:
        return self._sketch

    @property
    def graph(self) -> Graph:
        return self._sketch.graph

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def start(self, sketch: Sketch) -> None:
        """Show ``sketch``, with no history."""
        self._sketch = sketch
        self._undo.clear()
        self._redo.clear()
        self._key = None

    def change(self, graph: Graph, key: str | None = None) -> bool:
        """The graph is now ``graph``. False if it was already."""
        return self._step(replace(self._sketch, graph=graph), key)

    def show(self, sketch: Sketch) -> bool:
        """Another graph instead of this one: undo brings this one back."""
        return self._step(sketch, None, other=True)

    def _step(self, new: Sketch, key: str | None, *, other: bool = False) -> bool:
        old = self._sketch
        if new == old:
            return False
        now = self._clock()
        grows = key is not None and key == self._key and now - self._last < PAUSE and self._undo
        view = new.graph.view != old.graph.view
        if grows:
            last = self._undo.pop()
            old, view = last.before, view or last.view
        self._undo.append(_Step(old, new, view, other))
        del self._undo[:-MAX_STEPS]
        self._redo.clear()
        self._sketch = new
        self._key, self._last = key, now
        return True

    def end_step(self) -> None:
        """The next change starts a step of its own."""
        self._key = None

    def move(self, view: View) -> bool:
        """The plane was moved or zoomed: kept, but not a step."""
        if view == self.graph.view:
            return False
        self._sketch = replace(self._sketch, graph=replace(self.graph, view=view))
        return True

    def saved_as(self, saved_id: int | None) -> None:
        """The graph now belongs to the saved graph ``saved_id``: not a step. So does it as
        it was before its last changes, or undoing one would lose where it is saved."""
        self._sketch = replace(self._sketch, saved_id=saved_id)
        self._key = None
        for at in range(len(self._undo) - 1, -1, -1):
            step = self._undo[at]
            step = replace(step, after=replace(step.after, saved_id=saved_id))
            if not step.other:
                step = replace(step, before=replace(step.before, saved_id=saved_id))
            self._undo[at] = step
            if step.other:
                break
        for at in range(len(self._redo) - 1, -1, -1):
            step = self._redo[at]
            step = replace(step, before=replace(step.before, saved_id=saved_id))
            if not step.other:
                step = replace(step, after=replace(step.after, saved_id=saved_id))
            self._redo[at] = step
            if step.other:
                break

    def undo(self) -> bool:
        if not self._undo:
            return False
        step = self._undo.pop()
        self._redo.append(step)
        self._go(step.before, step.view)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        step = self._redo.pop()
        self._undo.append(step)
        self._go(step.after, step.view)
        return True

    def _go(self, sketch: Sketch, view: bool) -> None:
        if not view:
            sketch = replace(sketch, graph=replace(sketch.graph, view=self.graph.view))
        self._sketch = sketch
        self._key = None
