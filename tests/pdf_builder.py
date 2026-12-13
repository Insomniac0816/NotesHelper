"""Build small synthetic PDFs with pypdfium2 for importer tests.

Positions are in points from the TOP-left of the page, like the importer's boxes. Text uses
the standard Helvetica font, so no font file is needed.
"""

from __future__ import annotations

import ctypes
import math
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

RGBA = tuple[int, int, int, int]


@dataclass(frozen=True)
class TextOp:
    text: str
    x: float
    top: float
    size: float
    mode: int
    rgba: RGBA
    angle: float  # degrees counter-clockwise, turned about the start of the baseline


@dataclass(frozen=True)
class ImageOp:
    x: float
    top: float
    width: float
    height: float
    px: tuple[int, int]
    colour: tuple[int, int, int]
    transparent_left: bool  # left half of the picture fully transparent (an alpha mask)
    frame: int = 0  # pixels of a grey band round the edge (like a panel's shadow)
    mark: bool = False  # a dark block in the middle (like a diagram's content)


@dataclass
class PageSpec:
    width: float = 600
    height: float = 800
    rotation: int = 0
    # Drawn in this order: later entries are on top.
    ops: list[TextOp | ImageOp] = field(default_factory=list)

    def text(
        self,
        text: str,
        x: float,
        top: float,
        size: float = 12,
        mode: int = 0,
        rgba: RGBA = (0, 0, 0, 255),
        angle: float = 0,
    ) -> PageSpec:
        """Text whose glyphs start about ``top`` points from the top edge. ``rgba``'s alpha
        makes it see-through; ``angle`` turns it counter-clockwise."""
        self.ops.append(TextOp(text, x, top, size, mode, rgba, angle))
        return self

    def spaced(self, text: str, x: float, top: float, size: float, gap: float) -> PageSpec:
        """Each letter as its own text object, ``gap`` points apart (letter-spaced text).
        A space in ``text`` moves on by ``size`` points instead of drawing a letter."""
        for ch in text:
            if ch == " ":
                x += size
                continue
            self.text(ch, x, top, size)
            x += 0.72 * size + gap  # about the width of H, A, N, D or O in Helvetica
        return self

    def image(
        self,
        x: float,
        top: float,
        width: float,
        height: float,
        px: tuple[int, int] = (20, 20),
        colour: tuple[int, int, int] = (200, 30, 30),
        transparent_left: bool = False,
        frame: int = 0,
        mark: bool = False,
    ) -> PageSpec:
        self.ops.append(ImageOp(x, top, width, height, px, colour, transparent_left, frame, mark))
        return self


def build_pdf(path: Path, pages: list[PageSpec]) -> Path:
    doc = pdfium.PdfDocument.new()
    for spec in pages:
        page = doc.new_page(spec.width, spec.height)
        for op in spec.ops:
            if isinstance(op, TextOp):
                _add_text(doc, page, spec, op)
            else:
                _add_image(doc, page, spec, op)
        if spec.rotation:
            page.set_rotation(spec.rotation)
        page.gen_content()
        page.close()
    doc.save(path)
    doc.close()
    return path


def _add_text(doc: pdfium.PdfDocument, page: pdfium.PdfPage, spec: PageSpec, op: TextOp) -> None:
    obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", ctypes.c_float(op.size))
    buf = ctypes.create_string_buffer((op.text + "\0").encode("utf-16-le"))
    raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)))
    baseline = spec.height - op.top - 0.72 * op.size
    cos, sin = math.cos(math.radians(op.angle)), math.sin(math.radians(op.angle))
    raw.FPDFPageObj_Transform(obj, cos, sin, -sin, cos, op.x, baseline)
    raw.FPDFPageObj_SetFillColor(obj, *op.rgba)
    raw.FPDFTextObj_SetTextRenderMode(obj, op.mode)
    raw.FPDFPage_InsertObject(page.raw, obj)


def _add_image(doc: pdfium.PdfDocument, page: pdfium.PdfPage, spec: PageSpec, op: ImageOp) -> None:
    fmt = raw.FPDFBitmap_BGRA if op.transparent_left else raw.FPDFBitmap_BGR
    bitmap = pdfium.PdfBitmap.new_native(op.px[0], op.px[1], fmt)
    w, h = op.px
    if op.frame:
        bitmap.fill_rect((150, 150, 150, 255), 0, 0, w, h)
    bitmap.fill_rect((*op.colour, 255), op.frame, op.frame, w - 2 * op.frame, h - 2 * op.frame)
    if op.mark:
        bitmap.fill_rect((20, 20, 20, 255), w * 2 // 5, h * 2 // 5, w // 5, h // 5)
    if op.transparent_left:  # PDFium turns the alpha channel into a soft mask
        bitmap.fill_rect((0, 0, 0, 0), 0, 0, op.px[0] // 2, op.px[1])
    image = pdfium.PdfImage.new(doc)
    image.set_bitmap(bitmap)
    bottom = spec.height - op.top - op.height
    image.set_matrix(pdfium.PdfMatrix().scale(op.width, op.height).translate(op.x, bottom))
    page.insert_obj(image)
    bitmap.close()


@dataclass(frozen=True)
class Png:
    width: int
    height: int
    channels: int  # 1 grey, 3 RGB, 4 RGBA
    rows: list[bytes]  # unfiltered pixel rows

    def pixel(self, x: int, y: int) -> tuple[int, ...]:
        return tuple(self.rows[y][x * self.channels : (x + 1) * self.channels])


def read_png(path: Path) -> Png:
    """Read a PNG written by the importer (8-bit, filter type 0 on every row)."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, header, idat = 8, b"", b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + length]
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    width, height, _depth, colour_type = struct.unpack(">IIBB", header[:10])
    channels = {0: 1, 2: 3, 6: 4}[colour_type]
    raw_rows = zlib.decompress(idat)
    stride = 1 + width * channels
    rows = [raw_rows[y * stride + 1 : (y + 1) * stride] for y in range(height)]
    assert all(raw_rows[y * stride] == 0 for y in range(height))
    return Png(width, height, channels, rows)
