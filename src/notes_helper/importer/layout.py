"""Reading order of boxes on a page, by recursive XY-cut. Pure geometry; no Qt, no PDF.

The page is split along whitespace, in this order of preference:

1. A horizontal gap of at least ``section_gap`` across the whole region (a break between a
   title and the body, or before a row that spans the page) splits it into an upper and a
   lower part.
2. A vertical channel of at least ``column_gap`` down the whole region splits it into
   columns, read left to right, each one top to bottom before the next.
3. Otherwise the widest horizontal gap splits it into an upper and a lower part.

A region that cannot be split is read top to bottom, then left to right. Columns win over
ordinary line gaps, so two columns whose lines happen to line up are not read across.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from notes_helper.importer.items import Box

# Boxes closer than this (points) along an axis are treated as touching.
_TOUCH = 0.5


def reading_order(
    boxes: Sequence[Box],
    column_gap: float,
    section_gap: float = math.inf,
    backgrounds: Sequence[Box] = (),
) -> list[int]:
    """Indices of ``boxes`` in reading order.

    ``backgrounds`` are boxes other things are drawn on (a picture behind text). They take
    no part in the cuts, which they would block, and are placed just before the first box
    whose centre lies inside them. Their indices follow those of ``boxes``: background ``i``
    has index ``len(boxes) + i``.
    """
    order = _xy_cut(list(range(len(boxes))), boxes, column_gap, section_gap)
    if not backgrounds:
        return order
    pending = sorted(range(len(backgrounds)), key=lambda i: (backgrounds[i][1], backgrounds[i][0]))
    result: list[int] = []
    for idx in order:
        cx, cy = _centre(boxes[idx])
        for b in [b for b in pending if _inside(cx, cy, backgrounds[b])]:
            result.append(len(boxes) + b)
            pending.remove(b)
        result.append(idx)
    # A background with nothing on it is read where its top edge falls.
    for b in pending:
        top = backgrounds[b][1]
        at = next((k for k, i in enumerate(result) if _top_of(i, boxes, backgrounds) > top), None)
        result.insert(len(result) if at is None else at, len(boxes) + b)
    return result


def _top_of(index: int, boxes: Sequence[Box], backgrounds: Sequence[Box]) -> float:
    return boxes[index][1] if index < len(boxes) else backgrounds[index - len(boxes)][1]


def _centre(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _inside(x: float, y: float, box: Box) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _xy_cut(
    idx: list[int], boxes: Sequence[Box], column_gap: float, section_gap: float
) -> list[int]:
    if len(idx) <= 1:
        return idx
    y_cut = _widest_gap(idx, boxes, lo=1, hi=3)
    x_cut = _widest_gap(idx, boxes, lo=0, hi=2)
    if y_cut is not None and y_cut[1] >= section_gap:
        at, hi = y_cut[0], 3
    elif x_cut is not None and x_cut[1] >= column_gap:
        at, hi = x_cut[0], 2
    elif y_cut is not None:
        at, hi = y_cut[0], 3
    else:
        return sorted(idx, key=lambda i: (boxes[i][1], boxes[i][0]))
    first = [i for i in idx if boxes[i][hi] <= at]
    second = [i for i in idx if boxes[i][hi] > at]
    return _xy_cut(first, boxes, column_gap, section_gap) + _xy_cut(
        second, boxes, column_gap, section_gap
    )


def _widest_gap(
    idx: list[int], boxes: Sequence[Box], lo: int, hi: int
) -> tuple[float, float] | None:
    """The widest empty interval in the projection of the boxes onto one axis, as
    ``(middle, width)``. None if the projection has no gap."""
    spans = sorted((boxes[i][lo], boxes[i][hi]) for i in idx)
    best: tuple[float, float] | None = None
    reach = spans[0][1]
    for start, end in spans[1:]:
        gap = start - reach
        if gap > _TOUCH and (best is None or gap > best[1]):
            best = (reach, gap)
        reach = max(reach, end)
    if best is None:
        return None
    # Cut in the middle of the gap so boxes ending exactly at its edge fall on one side.
    return best[0] + best[1] / 2, best[1]
