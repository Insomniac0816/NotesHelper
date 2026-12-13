"""Draw a PDF page as pixels, for showing the original page beside the tree. Must not import
Qt: the UI wraps the pixels in a QImage.

The picture is of the page **as the viewer shows it** (after ``/Rotate``, inside the crop
box), the same space the importer's boxes are in, so a box times ``RenderedPage.scale``
is the box in pixels.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium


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
        self._pdf: Any = pdfium.PdfDocument(pdf_path)

    def __len__(self) -> int:
        return len(self._pdf)

    def render(self, number: int, scale: float) -> RenderedPage:
        """Page ``number`` (counting from 1) at ``scale`` pixels per point."""
        if not 1 <= number <= len(self):
            raise IndexError(f"No page {number} in a PDF of {len(self)} pages")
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
        self._pdf.close()
