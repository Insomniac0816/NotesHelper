"""The room kept on the page for rows not made yet (task 9.10).

A long note has thousands of rows, and a widget for each takes seconds to make. ``NoteView``
makes only those near the view; a ``Filler`` stands in for each run of the others, as tall as
they are expected to be, so the scroll bar covers the whole note. As the student scrolls near
it, the view puts real rows in its place.

``expected_height`` guesses a row's height from its kind and the length of its text, with no
text laid out. A guess that is off moves only the scroll bar: ``NoteView`` keeps what is in
view where it is when the real rows come in.
"""

from __future__ import annotations

import bisect
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Final

from PySide6.QtGui import QFont, QFontMetricsF, QPaintEvent
from PySide6.QtWidgets import QWidget

from notes_helper.core.model import Node, NodeType
from notes_helper.core.toolbar import size_scale
from notes_helper.ui.reader.node_row import (
    EDIT_PAD_X,
    EDIT_PAD_Y,
    GUTTER,
    HANDLE_SPACE,
    IMAGE_GAP,
    ROW_LOOK,
    TAG_SPACE,
    RowKind,
)

PICTURE_HEIGHT: Final = 180  # a picture's, before its file is read
DRAWING_HEIGHT: Final = 300  # a graph or a chart
EQUATION_LINES: Final = 2.0  # a typed equation, in lines of text
CELL_PAD: Final = 14  # above and below the text of a table's row
PLAIN_TEXT: Final = "the quick brown fox jumps over the lazy dog and runs on"
WIDE_FROM: Final = "\u2e80"  # Chinese, Japanese and Korean characters: as wide as they are tall


class Filler(QWidget):
    """Empty room for the rows ``ids`` (on the page itself also blocks), in reading order.
    ``seen`` is called if it is ever painted: rows are missing where the student looks."""

    def __init__(self, ids: list[int], seen: Callable[[], None], parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("rowFiller")
        self.ids = ids
        self._seen = seen
        self._tops: list[int] = []  # where each of ``ids`` starts
        self._bottoms: list[int] = []

    def measure(self, heights: Sequence[int | None], gap: int) -> bool:
        """Take the room for rows of ``heights`` (None: not shown), ``gap`` between them.
        True if the filler's height changed."""
        tops: list[int] = []
        bottoms: list[int] = []
        y = 0
        first = True
        for height in heights:
            if height is None:
                tops.append(y)
            else:
                if not first:
                    y += gap
                first = False
                tops.append(y)
                y += height
            bottoms.append(y)
        self._tops, self._bottoms = tops, bottoms
        if first:  # nothing in it shows: no room, and no gap around it
            changed = not self.isHidden()
            self.hide()
            return changed
        changed = self.isHidden() or self.height() != y or self.minimumHeight() != y
        self.setFixedHeight(y)
        self.show()
        return changed

    def top_of(self, node_id: int) -> int:
        """Where the row or block ``node_id`` is expected to start, in the filler."""
        return self._tops[self.ids.index(node_id)]

    def between(self, top: int, bottom: int) -> list[int]:
        """The rows and blocks shown from ``top`` to ``bottom`` (filler coordinates)."""
        start = bisect.bisect_right(self._bottoms, top)
        end = bisect.bisect_left(self._tops, bottom)
        return [self.ids[i] for i in range(start, end) if self._bottoms[i] > self._tops[i]]

    def at(self, y: int) -> int | None:
        """The row or block expected at ``y``, if any."""
        found = self.between(y, y + 1)
        return found[0] if found else None

    def paintEvent(self, event: QPaintEvent) -> None:
        self._seen()


@dataclass
class RowLook:
    """What a row's expected height depends on, besides its node. ``families``: the note's
    fonts (none: the app's own)."""

    text_size: int
    leading: float
    families: list[str]
    editing: bool
    tags: bool  # room is kept for page tags
    _fonts: dict[tuple[RowKind, int], tuple[float, float]] = field(default_factory=dict)

    def metrics(self, kind: RowKind, px: int) -> tuple[float, float]:
        """The height of a line and the usual width of a character."""
        known = self._fonts.get((kind, px))
        if known is None:
            font = QFont()
            if self.families:
                font.setFamilies(self.families)
            font.setPixelSize(px)
            font.setWeight(ROW_LOOK[kind][1])
            measured = QFontMetricsF(font)
            char = measured.averageCharWidth()
            if sys.platform == "darwin":  # there it counts every wide character of the font
                char = measured.horizontalAdvance(PLAIN_TEXT) / len(PLAIN_TEXT)
            known = self._fonts[(kind, px)] = (measured.height(), char)
        return known


def _text_width(text: str, char: float, px: int) -> float:
    if text.isascii():
        return len(text) * char
    wide = sum(1 for c in text if c >= WIDE_FROM)
    return wide * px + (len(text) - wide) * char


def expected_height(node: Node, kind: RowKind, indent: int, width: int, look: RowLook) -> int:
    """About how tall the row of ``node`` is, ``width`` wide."""
    if node.type is NodeType.IMAGE:
        kind = RowKind.IMAGE
    elif node.type is NodeType.EQUATION:
        kind = RowKind.EQUATION
    scale, _weight, above, below = ROW_LOOK[kind]
    px = max(round(look.text_size * scale * size_scale(node.style.size)), 8)
    line, char = look.metrics(kind, px)
    line += round(px * look.leading)
    pad = above + below + (2 * EDIT_PAD_Y if look.editing else 0)
    if node.type is NodeType.EQUATION:
        return round(pad + EQUATION_LINES * line)
    if node.type is NodeType.TABLE:
        rows = max(node.content.count("[") - 1, 1)  # its cells are JSON, a list for each row
        return round(pad + rows * (line + CELL_PAD))
    room = width - indent - GUTTER - (TAG_SPACE if look.tags and node.source_page else 8)
    if look.editing:
        room -= HANDLE_SPACE + 2 * EDIT_PAD_X
    room = max(room, 40)
    text = node.content
    parts = text.split("\n") if "\n" in text else [text]
    lines = sum(max(math.ceil(_text_width(part, char, px) / room), 1) for part in parts)
    if node.type is NodeType.IMAGE:
        picture = DRAWING_HEIGHT if node.graph is not None else PICTURE_HEIGHT
        caption = IMAGE_GAP + lines * line if text or look.editing else 0
        return round(pad + picture + caption)
    return round(pad + lines * line)
