"""Where the PDF pane is in a note's PDF (task 5.8): the page and the zoom, kept per note
in the view settings, and the zoom steps and fits. No widgets here.

Zoom is in percent: 100% shows a point as 96/72 logical pixels, the size the page would
print at. Fit Width and Fit Page follow the pane's size and may pass the 50% to 400%
range of the zoom buttons (a tiny or a huge page).

The pane shows one page at a time, or every page in one vertical strip (Continuous). The
strip's helpers place the pages (``strip_tops``), find the page at a height
(``page_at``), and list the pages in view (``pages_between``) plus a page either side
(``with_buffer``): only those are drawn.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

POINT_PX: Final = 96 / 72  # logical pixels per point at 100%
ZOOM_STEPS: Final = (50, 67, 75, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400)
MIN_ZOOM: Final = ZOOM_STEPS[0]
MAX_ZOOM: Final = ZOOM_STEPS[-1]
FIT_LIMITS: Final = (10.0, 800.0)  # a fit may pass the zoom range: a tiny or huge page

PAGE_GAP: Final = 12  # pixels between the pages of the strip
BUFFER_PAGES: Final = 1  # pages drawn above and below those in view

NOTE_WIDER: Final = 0.65  # the note's share of the split for each preset
HALF_AND_HALF: Final = 0.5
PDF_WIDER: Final = 0.35


class PdfMode(StrEnum):
    """The reader's three views, chosen in its header. One for the whole app."""

    NOTES = "notes"  # Notes only: the reader as before
    SPLIT = "split"  # the note on the left, the PDF on the right
    PDF = "pdf"  # the PDF across the reader, the sidebar kept


MODE_ORDER: Final = (PdfMode.NOTES, PdfMode.SPLIT, PdfMode.PDF)


def next_mode(mode: PdfMode) -> PdfMode:
    """The mode after ``mode``, as Ctrl/Cmd+\\ steps through them."""
    return MODE_ORDER[(MODE_ORDER.index(mode) + 1) % len(MODE_ORDER)]


def clamp_share(share: float) -> float:
    """The note's share of the split, kept off the edges (each side has a minimum width
    too)."""
    return min(max(share, 0.15), 0.85)


class ScrollMode(StrEnum):
    """How the pane shows the PDF; one for the whole app."""

    SINGLE = "single"  # one page at a time
    CONTINUOUS = "continuous"  # every page in one strip, scrolled through


def strip_tops(heights: Sequence[int], gap: int = PAGE_GAP, margin: int = 0) -> list[int]:
    """The top of each page of the strip, for pages ``heights`` pixels tall."""
    tops, y = [], margin
    for height in heights:
        tops.append(y)
        y += height + gap
    return tops


def page_at(tops: Sequence[int], heights: Sequence[int], y: float) -> int:
    """The page (from 1) at height ``y`` of the strip. In the gap between two pages, the
    one above; above the first page, the first; below the last, the last."""
    if not tops:
        return 1
    index = max(bisect_right(tops, y) - 1, 0)
    return min(index, len(tops) - 1) + 1


def pages_between(
    tops: Sequence[int], heights: Sequence[int], top: float, bottom: float
) -> list[int]:
    """The pages (from 1) of which some part lies between ``top`` and ``bottom``."""
    if not tops:
        return []
    first = page_at(tops, heights, top)
    if tops[first - 1] + heights[first - 1] <= top and first < len(tops):
        first += 1  # ``top`` is in the gap below page ``first``
    last = page_at(tops, heights, bottom)
    if tops[last - 1] >= bottom and last > first:
        last -= 1
    return list(range(first, last + 1))


def with_buffer(pages: Sequence[int], count: int, buffer: int = BUFFER_PAGES) -> list[int]:
    """``pages`` and ``buffer`` pages either side of them, within 1 to ``count``."""
    if not pages:
        return []
    return list(range(max(min(pages) - buffer, 1), min(max(pages) + buffer, count) + 1))


class Fit(StrEnum):
    WIDTH = "width"
    PAGE = "page"
    NONE = "none"  # the zoom the student chose


@dataclass(frozen=True)
class PdfPlace:
    """Where the pane is in a note's PDF: kept per note in the view settings."""

    page: int = 1
    fit: Fit = Fit.WIDTH
    zoom: float = 100.0  # percent, when ``fit`` is NONE

    def encode(self) -> str:
        zoom = self.fit.value if self.fit is not Fit.NONE else f"{self.zoom:g}"
        return f"{self.page}:{zoom}"

    @classmethod
    def decode(cls, value: object) -> PdfPlace | None:
        if not isinstance(value, str):
            return None
        page_text, _, zoom_text = value.partition(":")
        try:
            page = max(int(page_text), 1)
        except ValueError:
            return None
        if zoom_text in (Fit.WIDTH.value, Fit.PAGE.value):
            return cls(page, Fit(zoom_text))
        try:
            return cls(page, Fit.NONE, clamp_zoom(float(zoom_text)))
        except ValueError:
            return cls(page)


def clamp_zoom(percent: float) -> float:
    return min(max(percent, MIN_ZOOM), MAX_ZOOM)


def zoom_in(percent: float) -> float:
    """The next zoom step above ``percent``."""
    return next((s for s in ZOOM_STEPS if s > percent + 0.5), MAX_ZOOM)


def zoom_out(percent: float) -> float:
    """The next zoom step below ``percent``."""
    return next((s for s in reversed(ZOOM_STEPS) if s < percent - 0.5), MIN_ZOOM)


def _fit_limits(percent: float) -> float:
    return min(max(percent, FIT_LIMITS[0]), FIT_LIMITS[1])


def fit_width_zoom(page: tuple[float, float], width: float) -> float:
    """The zoom (percent) that makes a page ``page`` points in size ``width`` px wide."""
    return _fit_limits(width / (page[0] * POINT_PX) * 100) if page[0] > 0 else 100.0


def fit_page_zoom(page: tuple[float, float], width: float, height: float) -> float:
    """The zoom (percent) that shows the whole page in ``width`` x ``height`` px."""
    if page[0] <= 0 or page[1] <= 0:
        return 100.0
    return _fit_limits(min(width / page[0], height / page[1]) / POINT_PX * 100)


def zoom_text(percent: float) -> str:
    return f"{round(percent)}%"


def page_count_text(count: int) -> str:
    return f"of {count}"
