"""Read part of a page of the original PDF: the crop tool (task 8.2). Must not import Qt.

A crop box is in points on the page **as shown** (after ``/Rotate``, inside the crop box,
origin top-left), the space of the importer's boxes and of the reader's PDF pane.

- ``crop_lines``: the visible text in the box, as lines. The import rules apply: invisible
  text and text under a picture drawn on top of it are not what the student sees, so they
  are left out (``extract`` marks them hidden). A character counts as in the box when the
  centre of its box is. Lines are read by position: columns left to right, each top to
  bottom (``layout.reading_order``), as the student sees them, rather than in the PDF's
  own text order, which is often jumbled on slides.
- ``crop_png``: the box drawn as a sharp PNG, at ``CROP_SCALE`` pixels per point, the
  longer side capped at ``MAX_SIDE_PX``.

A box over a picture alone has no lines: ``scan.crop_text`` reads its text with OCR.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

import pypdfium2 as pdfium

from notes_helper.importer.extract import (
    _apply_scripts,
    _bitmap_pixels,
    _collect_chars,
    _collect_objects,
    _Pixels,
    _segment,
    _to_line,
    _View,
    in_reading_order,
)
from notes_helper.importer.items import Box, ExtractConfig, Line
from notes_helper.importer.render import PDFIUM_LOCK

CROP_SCALE: Final = 3.0  # pixels per point: sharp on a 2x screen, zoomed in a little
MAX_SIDE_PX: Final = 2048  # the longer side of a cropped picture, at most
MIN_SIDE_PT: Final = 1.0  # a box thinner than this has nothing in it


def clip_box(box: Box, width: float, height: float) -> Box | None:
    """``box`` (corners in any order) clipped to a ``width`` by ``height`` page, or None
    if hardly any of it is on the page."""
    x0, y0 = max(min(box[0], box[2]), 0.0), max(min(box[1], box[3]), 0.0)
    x1, y1 = min(max(box[0], box[2]), width), min(max(box[1], box[3]), height)
    if x1 - x0 < MIN_SIDE_PT or y1 - y0 < MIN_SIDE_PT:
        return None
    return (x0, y0, x1, y1)


def _inside(box: Box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _view(page: Any) -> _View:
    left, bottom, right, top = page.get_cropbox()
    return _View(left, top, right - left, top - bottom, page.get_rotation() % 360)


def crop_lines(
    pdf_path: Path, number: int, box: Box, config: ExtractConfig | None = None
) -> list[str]:
    """The visible text inside ``box`` on page ``number`` (counting from 1), one string a
    line, in reading order by position. Empty when the box has no visible text."""
    config = config or ExtractConfig()
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_path)
        try:
            if not 1 <= number <= len(pdf):
                return []
            page = pdf[number - 1]
            try:
                view = _view(page)
                clipped = clip_box(box, *view.size)
                if clipped is None:
                    return []
                textpage = page.get_textpage()
                try:
                    images, z_of = _collect_objects(page, view, config)
                    chars = _collect_chars(textpage, view, z_of, images, config)
                finally:
                    textpage.close()
            finally:
                page.close()
        finally:
            pdf.close()
    kept = [
        c
        for c in chars
        if not c.hidden and _inside(clipped, (c.box[0] + c.box[2]) / 2, (c.box[1] + c.box[3]) / 2)
    ]
    segments = _segment(kept, config)
    _apply_scripts(segments)
    lines = [line for seg in segments if (line := _to_line(seg, number, config)).text.strip()]
    ordered = in_reading_order(lines, [], config)
    return [item.text.strip() for item in ordered if isinstance(item, Line)]


def crop_scale(box: Box, scale: float = CROP_SCALE, max_side: int = MAX_SIDE_PX) -> float:
    """Pixels per point to draw ``box`` at: ``scale``, less if its longer side would pass
    ``max_side`` pixels."""
    longer = max(box[2] - box[0], box[3] - box[1], MIN_SIDE_PT)
    return min(scale, max_side / longer)


def crop_png(pdf_path: Path, number: int, box: Box) -> bytes | None:
    """``box`` on page ``number`` (counting from 1) drawn as a PNG, or None if the box is
    not on the page or the page cannot be drawn."""
    drawn = crop_pixels(pdf_path, number, box)
    return drawn[0].png() if drawn is not None else None


def crop_pixels(pdf_path: Path, number: int, box: Box) -> tuple[_Pixels, Box] | None:
    """``box`` on page ``number`` drawn at ``crop_scale``, and the part of it on the page;
    None as for ``crop_png``."""
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_path)
        try:
            if not 1 <= number <= len(pdf):
                return None
            page = pdf[number - 1]
            try:
                width, height = (float(v) for v in page.get_size())
                clipped = clip_box(box, width, height)
                if clipped is None:
                    return None
                x0, top, x1, bottom = clipped
                # pypdfium2 crops the page as drawn (rotated), by how much to take off
                # each side: left, bottom, right, top.
                bitmap = page.render(
                    scale=crop_scale(clipped),
                    crop=(x0, height - bottom, width - x1, top),
                )
                try:
                    pixels = _bitmap_pixels(bitmap)
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()
    return (pixels, clipped) if pixels is not None else None
