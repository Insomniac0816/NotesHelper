"""Draw a PDF page as pixels, for showing the original page beside the tree. Must not import
Qt: the UI wraps the pixels in a QImage.

The picture is of the page **as the viewer shows it** (after ``/Rotate``, inside the crop
box), the same space the importer's boxes are in, so a box times ``RenderedPage.scale``
is the box in pixels.

pdfium is not thread-safe, even across separate documents: every call into it holds
``PDFIUM_LOCK``, so the reader's page worker (task 5.8) and an import never run at once.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium

PDFIUM_LOCK = threading.RLock()
"""Held around every pdfium call, on whatever thread it is made."""


@dataclass(frozen=True)
class RenderedPage:
    width: int  # pixels
    height: int
    stride: int  # bytes per row
    data: bytes  # RGBX, 4 bytes a pixel, the X byte unused
    scale: float  # pixels per point


class PageRenderer:
    """Keeps one PDF open and draws its pages. Not thread-safe: use it on one thread.
    Call ``close()`` when done, so the file is not held open."""

    def __init__(self, pdf_path: Path) -> None:
        with PDFIUM_LOCK:
            self._pdf: Any = pdfium.PdfDocument(pdf_path)
            self._count: int = len(self._pdf)

    def __len__(self) -> int:
        return self._count

    def page_sizes(self) -> list[tuple[float, float]]:
        """Every page's size in points, as the viewer shows it (after ``/Rotate``), without
        drawing any of them."""
        with PDFIUM_LOCK:
            sizes = [self._pdf.get_page_size(i) for i in range(self._count)]
        return [(float(w), float(h)) for w, h in sizes]

    def render(self, number: int, scale: float) -> RenderedPage:
        """Page ``number`` (counting from 1) at ``scale`` pixels per point."""
        if not 1 <= number <= len(self):
            raise IndexError(f"No page {number} in a PDF of {len(self)} pages")
        with PDFIUM_LOCK:
            return self._render(number, scale)

    def _render(self, number: int, scale: float) -> RenderedPage:
        page = self._pdf[number - 1]
        try:
            bitmap = page.render(scale=scale, rev_byteorder=True, prefer_bgrx=True)
            try:
                return RenderedPage(
                    width=bitmap.width,
                    height=bitmap.height,
                    stride=bitmap.stride,
                    data=bytes(bitmap.buffer),
                    scale=scale,
                )
            finally:
                bitmap.close()
        finally:
            page.close()

    def close(self) -> None:
        with PDFIUM_LOCK:
            self._pdf.close()
