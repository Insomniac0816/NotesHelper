"""Build small synthetic PDFs with pypdfium2 for importer tests.

Positions are in points from the TOP-left of the page, like the importer's boxes. Text uses
the standard Helvetica font, so no font file is needed.

pdfium takes one call at a time, and the reader's page worker may be drawing: everything here
holds ``PDFIUM_LOCK``, and a test that opens a PDF itself does it with ``open_pdf`` (task 9.20).
"""

from __future__ import annotations

import ctypes
import math
import struct
import zlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from notes_helper.importer.render import PDFIUM_LOCK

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
    font_file: Path | None = None  # an embedded font instead of Helvetica
    font: str = "Helvetica"  # one of PDF's standard fonts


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


@dataclass(frozen=True)
class LineOp:
    x0: float
    top0: float
    x1: float
    top1: float


@dataclass
class PageSpec:
    width: float = 600
    height: float = 800
    rotation: int = 0
    # Drawn in this order: later entries are on top.
    ops: list[TextOp | ImageOp | LineOp] = field(default_factory=list)

    def text(
        self,
        text: str,
        x: float,
        top: float,
        size: float = 12,
        mode: int = 0,
        rgba: RGBA = (0, 0, 0, 255),
        angle: float = 0,
        font_file: Path | None = None,
        font: str = "Helvetica",
    ) -> PageSpec:
        """Text whose glyphs start about ``top`` points from the top edge. ``rgba``'s alpha
        makes it see-through; ``angle`` turns it counter-clockwise. ``font_file``: a font
        to embed and draw it in (a maths font, say) instead of Helvetica."""
        self.ops.append(TextOp(text, x, top, size, mode, rgba, angle, font_file, font))
        return self

    def line(self, x0: float, top0: float, x1: float, top1: float) -> PageSpec:
        """A thin black line, from the top edge down."""
        self.ops.append(LineOp(x0, top0, x1, top1))
        return self

    def grid(self, xs: list[float], tops: list[float]) -> PageSpec:
        """The lines of a table with these column and row edges."""
        for top in tops:
            self.line(xs[0], top, xs[-1], top)
        for x in xs:
            self.line(x, tops[0], x, tops[-1])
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


@contextmanager
def open_pdf(path: Path) -> Iterator[pdfium.PdfDocument]:
    """The PDF at ``path``, with the lock held until it is closed. Take what you need from its
    pages inside the ``with``."""
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(path)
        try:
            yield document
        finally:
            document.close()


def build_pdf(path: Path, pages: list[PageSpec]) -> Path:
    with PDFIUM_LOCK:
        return _build_pdf(path, pages)


def _build_pdf(path: Path, pages: list[PageSpec]) -> Path:
    doc = pdfium.PdfDocument.new()
    for spec in pages:
        page = doc.new_page(spec.width, spec.height)
        for op in spec.ops:
            if isinstance(op, TextOp):
                _add_text(doc, page, spec, op)
            elif isinstance(op, LineOp):
                drawn = raw.FPDFPageObj_CreateNewPath(op.x0, spec.height - op.top0)
                raw.FPDFPath_LineTo(drawn, op.x1, spec.height - op.top1)
                raw.FPDFPageObj_SetStrokeColor(drawn, 0, 0, 0, 255)
                raw.FPDFPageObj_SetStrokeWidth(drawn, 0.75)
                raw.FPDFPath_SetDrawMode(drawn, raw.FPDF_FILLMODE_NONE, True)
                raw.FPDFPage_InsertObject(page.raw, drawn)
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
    if op.font_file is None:
        obj = raw.FPDFPageObj_NewTextObj(doc.raw, op.font.encode(), ctypes.c_float(op.size))
    else:
        data = op.font_file.read_bytes()
        font = raw.FPDFText_LoadFont(
            doc.raw,
            ctypes.cast(ctypes.c_char_p(data), ctypes.POINTER(ctypes.c_uint8)),
            len(data),
            raw.FPDF_FONT_TRUETYPE,
            True,
        )
        assert font, f"PDFium could not load {op.font_file}"
        obj = raw.FPDFPageObj_CreateTextObj(doc.raw, font, ctypes.c_float(op.size))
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


# A ligature drawn as one glyph, as LaTeX does, and the letters the PDF says it stands for.
LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def build_ligature_pdf(path: Path, runs: Sequence[tuple[str, float, float, float]]) -> Path:
    """One 600 by 800 page of 20 pt text: ``runs`` are (text, x, top, angle). A character of
    ``LIGATURES`` in the text is one glyph that the font maps to two or three letters.
    pypdfium2 cannot write such a font, so the file is put together by hand."""
    codes = {ligature: number for number, ligature in enumerate(LIGATURES, start=1)}
    widths = [900 if codes.get(c) else 556 for c in [*codes, *map(chr, range(6, 127))]]
    mapped = [
        f"<{number:02x}> <{LIGATURES[ligature].encode('utf-16-be').hex()}>"
        for ligature, number in codes.items()
    ] + [f"<{code:02x}> <{code:04x}>" for code in range(32, 127)]
    cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "/CMapName /Test def /CMapType 2 def\n"
        "1 begincodespacerange <00> <ff> endcodespacerange\n"
        + "".join(
            f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar\n"
            for part in (mapped[:90], mapped[90:])
        )
        + "endcmap CMapName currentdict /CMap defineresource pop end end"
    )
    content = ""
    for text, x, top, angle in runs:
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        data = bytes(codes.get(c) or ord(c) for c in text).hex()
        content += (
            f"BT /F1 20 Tf {cos:.5f} {sin:.5f} {-sin:.5f} {cos:.5f} {x} {800 - top} Tm "
            f"<{data}> Tj ET\n"
        )
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 6 0 R "
        "/Resources << /Font << /F1 4 0 R >> >> >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 5 0 R /FirstChar 1 "
        f"/LastChar 126 /Widths [{' '.join(map(str, widths))}] "
        "/Encoding << /Type /Encoding /Differences [1 /ff /fi /fl /ffi /ffl] >> >>",
        f"<< /Length {len(cmap)} >>\nstream\n{cmap}\nendstream",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
    ]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("ascii"))
    return path


def lecture_pages(count: int, picture_px: tuple[int, int] = (480, 320)) -> list[PageSpec]:
    """A long slide lecture for timing the import (task 5.5): on each slide a title (a
    few run over two slides, "(cont.)"), bullets, a footer with the course and page
    number, and a logo in the corner; every second slide has a picture of its own."""
    pages: list[PageSpec] = []
    for index in range(count):
        number = index + 1
        topic = index // 2 + 1
        title = f"Topic {topic}" + (" (cont.)" if index % 2 else "")
        page = PageSpec(width=960, height=540).text(title, 60, 40, 28)
        for bullet in range(6):
            page.text(
                f"- Point {bullet + 1} about topic {topic}, slide {number}",
                80,
                110 + 34 * bullet,
                16,
            )
        page.image(880, 20, 50, 50, px=(64, 64), colour=(20, 60, 160))  # logo, every slide
        if index % 2 == 0:  # a picture of its own: a colour no other slide has
            colour = (index % 251, (index * 7) % 253, (index * 13) % 255)
            page.image(560, 120, 340, 220, px=picture_px, colour=colour, frame=6, mark=True)
        page.text("Course 101: Lecture notes", 60, 505, 10).text(str(number), 900, 505, 10)
        pages.append(page)
    return pages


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


def encrypted_pdf(path: Path) -> Path:
    """A one-page PDF protected by a user password nobody knows (PDFium reports
    ``FPDF_ERR_PASSWORD``). Written by hand: pypdfium2 cannot save encrypted files."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
        b"<< /Filter /Standard /V 1 /R 2 /O <"
        + b"ab" * 32
        + b"> /U <"
        + b"cd" * 32
        + b"> /P -4 >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    file_id = b"<" + b"00" * 16 + b">"
    out += b"trailer\n<< /Size %d /Root 1 0 R /Encrypt 4 0 R /ID [%s %s] >>\n" % (
        len(objects) + 1,
        file_id,
        file_id,
    )
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    path.write_bytes(bytes(out))
    return path
