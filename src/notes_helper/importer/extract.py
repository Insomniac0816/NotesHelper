"""Turn a PDF into ordered lines and image files, page by page. Must not import Qt.

Built on what the extraction spike found (``docs/spike-extraction.md``):

- Lines are built from characters, not from PDFium's own line breaks, which join runs far
  apart on one baseline (a footer, its year and the page number; side-by-side cards).
- Font size is the nominal size times the scale of the character's matrix.
- PDFium gives every letter of a ligature ("fi" drawn as one glyph) the glyph's whole box:
  they share it out, or the second letter would seem to step back and start a new line.
- Drawing order (``z``) comes from the content stream: later objects are on top. Text drawn
  invisibly (render mode 3) or under an image drawn after it is not what the student sees,
  so it is removed and flagged ``hidden_text``.
- Boxes are reported on the page as shown, after ``/Rotate``.

Nothing is dropped silently: hidden text and decorative images go to ``removed`` with a
reason, and keep everything needed to restore them.
"""

from __future__ import annotations

import ctypes
import dataclasses
import functools
import hashlib
import itertools
import math
import re
import statistics
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from notes_helper.core.table import Table
from notes_helper.importer.grids import Grid, Rule, find_grids, is_table
from notes_helper.importer.image_files import ImageWriter
from notes_helper.importer.items import (
    Box,
    ExtractConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
    ScannedPdfError,
)
from notes_helper.importer.layout import reading_order
from notes_helper.importer.maths import (
    MathsChar,
    MathsLine,
    document_maths_fonts,
    find_regions,
    formula_spans,
    is_maths_font,
)
from notes_helper.importer.maths import caption as maths_caption
from notes_helper.importer.maths import reading_order as maths_reading_order
from notes_helper.importer.png import PngMode, bgr_to_rgb, encode_png
from notes_helper.importer.render import PDFIUM_LOCK
from notes_helper.importer.scripts import Glyph, ScriptConfig, attach_point, find, render
from notes_helper.importer.symbol_fonts import pdf_symbol

ProgressCallback = Callable[[int, int], None]

_SLASH: Final = "\u0338"  # combining long solidus overlay: "=" and this are "≠"
_TEX_SYMBOLS: Final = re.compile(r"^CMSY\d")
_SUBSET_PREFIX: Final = re.compile(r"^[A-Z]{6}\+")
# A short label that belongs to the text after it, even across a tab: bullets (including
# symbol-font bullets in the private use area), "1.", "1.2", "a)", "(iv)".
_LABEL: Final = re.compile(
    r"^(?:[•▪▫◦●○■□►▸▶➢➤✓✔✗❖◆◇·*\-\u2013\u2014]|[\ue000-\uf8ff]"
    r"|\(?(?:\d{1,3}|[a-zA-Z]|[ivxIVX]{1,4})[.)]|\d{1,2}(?:\.\d{1,2}){1,3}\.?)$"
)
_INVISIBLE_MODES: Final = frozenset({raw.FPDF_TEXTRENDERMODE_INVISIBLE, 7})  # 7: clip only
_HYPHEN_MARKER: Final = 0x02  # PDFium's code for a hyphen at the end of a line
_BOLD_WEIGHT: Final = 600
# In a line with no space characters whose letters are at most this far apart (font sizes), a gap
# of ``_TIGHT_GAP_EM`` is a space: LaTeX's letters are within 0.04 of each other, its words 0.16.
_TOUCHING_EM: Final = 0.03
_TIGHT_GAP_EM: Final = 0.15
_RULE_PT: Final = 2.5  # a bar at most this thick is a line
_STRAIGHT_PT: Final = 0.5
_MAX_SEGMENTS: Final = 400  # a path of more is a drawing
_MATHS_SIGNS: Final = frozenset("=+\u2212<>\u2264\u2265\u2192")
# LaTeX's bold fonts, whose names and weights do not say so: CMBX10, CMSSBX10, CMB10, SFBX1000.
_TEX_BOLD: Final = re.compile(r"^(?:cm|sf|ec|la)(?:ss)?b(?:x|xti|xsl)?\d", re.IGNORECASE)
# How plain a picture is, is measured without this share of it on each side (its frame).
_PLAIN_MARGIN: Final = 0.1
_PLAIN_SHORT_MARGIN: Final = 0.25


def extract(
    pdf_path: Path,
    image_dir: Path | None,
    config: ExtractConfig | None = None,
    progress: ProgressCallback | None = None,
    *,
    scans: bool = False,
) -> ExtractResult:
    """Read every page of ``pdf_path``.

    Images are saved as PNG files in ``image_dir`` (created if needed), named by a hash of
    their data, so a picture repeated on many pages is stored once. Pass None to skip
    saving. The files are written on background threads (``image_files``) while the next
    pages are read; all are written by the time this returns. ``progress(done, total)`` is
    called after each page.

    Raises ``ScannedPdfError`` if no page has visible text, or if every page with text is
    only a picture (see ``Page.scanned``), unless ``scans`` is True: the caller then reads
    those pages with OCR (``scan``). ``pypdfium2.PdfiumError`` means the file could
    not be opened (damaged, or protected by a password). On any error, images saved by
    this call are deleted again.
    """
    config = config or ExtractConfig()
    writer = ImageWriter()
    try:
        pages, removed = _extract_pages(pdf_path, image_dir, config, progress, writer)
        writer.finish()
        if not scans and is_scan(pages):
            raise ScannedPdfError()
    except BaseException:
        # Nothing is imported, so leave no image files behind.
        writer.abort()
        for path in writer.paths:
            path.unlink(missing_ok=True)
        raise
    return ExtractResult(pages=tuple(pages), removed=tuple(removed))


def is_scan(pages: Iterable[Page]) -> bool:
    """True if no page has text of its own: each is only a picture, or empty."""
    return all(page.scanned or not has_text(page) for page in pages)


def has_text(page: Page) -> bool:
    """Lines, or a picture whose text is its caption (a display equation)."""
    return bool(page.lines) or any(image.caption for image in page.images)


def _extract_pages(
    pdf_path: Path,
    image_dir: Path | None,
    config: ExtractConfig,
    progress: ProgressCallback | None,
    writer: ImageWriter,
) -> tuple[list[Page], list[Removed]]:
    with PDFIUM_LOCK:  # one pdfium call at a time, across threads (see importer.render)
        pdf = pdfium.PdfDocument(pdf_path)
    try:
        pages: list[Page] = []
        removed: list[Removed] = []
        with PDFIUM_LOCK:
            total = len(pdf)
        plain: dict[str, float] = {}  # plain share by image digest, to decode each once
        for index in range(total):
            with PDFIUM_LOCK:  # a page at a time, so the reader can draw in between
                page, page_removed = _extract_page(pdf, index, image_dir, config, writer, plain)
            pages.append(page)
            removed.extend(page_removed)
            if progress is not None:
                progress(index + 1, total)
        return pages, removed
    finally:
        with PDFIUM_LOCK:
            pdf.close()


# --- Geometry --------------------------------------------------------------------------


@dataclass(frozen=True)
class _View:
    """Maps PDFium's unrotated page coordinates to the page as shown."""

    left: float
    top: float
    width: float  # unrotated
    height: float
    rotation: int  # clockwise

    @property
    def size(self) -> tuple[float, float]:
        if self.rotation in (90, 270):
            return self.height, self.width
        return self.width, self.height

    def box(self, left: float, bottom: float, right: float, top: float) -> Box:
        """A PDF rectangle (origin bottom-left) as a box on the page as shown."""
        x0, t, x1, b = left - self.left, self.top - top, right - self.left, self.top - bottom
        w, h = self.width, self.height
        match self.rotation:
            case 90:
                return (h - b, x0, h - t, x1)
            case 180:
                return (w - x1, h - b, w - x0, h - t)
            case 270:
                return (t, w - x1, b, w - x0)
            case _:
                return (x0, t, x1, b)


def _area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _contains(outer: Box, inner: Box, slack: float) -> bool:
    return (
        outer[0] - slack <= inner[0]
        and outer[1] - slack <= inner[1]
        and outer[2] + slack >= inner[2]
        and outer[3] + slack >= inner[3]
    )


def _intersects(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _clip(box: Box, width: float, height: float) -> Box:
    return (max(0.0, box[0]), max(0.0, box[1]), min(width, box[2]), min(height, box[3]))


def _union(boxes: Iterable[Box]) -> Box:
    bs = list(boxes)
    return (
        min(b[0] for b in bs),
        min(b[1] for b in bs),
        max(b[2] for b in bs),
        max(b[3] for b in bs),
    )


def _project(box: Box, vx: float, vy: float) -> tuple[float, float]:
    """Extent of a box along the direction (vx, vy)."""
    if vy == 0 and vx == 1:  # nearly all text: level, and measured along or across
        return box[0], box[2]
    if vx == 0 and vy == 1:
        return box[1], box[3]
    values = [x * vx + y * vy for x in (box[0], box[2]) for y in (box[1], box[3])]
    return min(values), max(values)


# --- Page objects ----------------------------------------------------------------------


@dataclass(frozen=True)
class _ImageObj:
    obj: pdfium.PdfImage
    z: int
    box: Box  # clipped to the page
    on_page: bool
    pixel_size: tuple[int, int]
    digest: str
    shadow: bool = False  # the shadow of the text drawn right after it (``_is_shadow``)


def _addr(handle: Any) -> int:
    return ctypes.cast(handle, ctypes.c_void_p).value or 0


@dataclass
class _Rules:
    """The straight lines drawn on a page, for its tables (``grids``)."""

    across: list[Rule] = field(default_factory=list)
    down: list[Rule] = field(default_factory=list)

    def add(self, box: Box) -> None:
        """A thin bar is a line, and a box is its four edges."""
        x0, top, x1, bottom = box
        if bottom - top <= _RULE_PT:
            if x1 - x0 > _RULE_PT:
                self.across.append(Rule((top + bottom) / 2, x0, x1))
        elif x1 - x0 <= _RULE_PT:
            self.down.append(Rule((x0 + x1) / 2, top, bottom))
        else:
            self.across += [Rule(top, x0, x1), Rule(bottom, x0, x1)]
            self.down += [Rule(x0, top, bottom), Rule(x1, top, bottom)]


def _add_path(
    rules: _Rules, obj: pdfium.PdfObject, view: _View, forms: list[pdfium.PdfMatrix]
) -> None:
    """Add the lines a path draws: a bar or a box, or a stroked path of upright lines."""
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    if not raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fill), ctypes.byref(stroke)):
        return
    if not (fill.value or stroke.value):
        return  # only a clip: nothing is drawn
    left, bottom, right, top = obj.get_bounds()
    for parent in reversed(forms):
        left, bottom, right, top = parent.on_rect(left, bottom, right, top)
    box = view.box(left, bottom, right, top)
    count = raw.FPDFPath_CountSegments(obj.raw)
    thin = min(box[2] - box[0], box[3] - box[1]) <= _RULE_PT
    if not thin and not 4 <= count <= _MAX_SEGMENTS:
        return
    if thin:
        rules.add(box)
        return
    matrix = obj.get_matrix()
    for parent in reversed(forms):
        matrix = matrix.multiply(parent)
    pieces: list[Box] = []
    here = start = (0.0, 0.0)
    for i in range(count):
        segment = raw.FPDFPath_GetPathSegment(obj.raw, i)
        kind = raw.FPDFPathSegment_GetType(segment)
        if kind == raw.FPDF_SEGMENT_BEZIERTO:
            return  # a rounded or drawn shape
        x, y = ctypes.c_float(), ctypes.c_float()
        raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
        px, py = matrix.on_point(x.value, y.value)
        point = view.box(px, py, px, py)[:2]
        if kind == raw.FPDF_SEGMENT_MOVETO:
            start = point
        else:
            pieces.append((*here, *point))
        here = point
        if raw.FPDFPathSegment_GetClose(segment) and here != start:
            pieces.append((*here, *start))
            here = start
    for x0, y0, x1, y1 in pieces:
        if abs(x1 - x0) > _STRAIGHT_PT and abs(y1 - y0) > _STRAIGHT_PT:
            return  # a slanted line: a drawing
    for x0, y0, x1, y1 in pieces:
        if max(abs(x1 - x0), abs(y1 - y0)) > _RULE_PT:
            rules.add((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))


def _collect_objects(
    page: pdfium.PdfPage,
    view: _View,
    config: ExtractConfig | None = None,
    rules: _Rules | None = None,
) -> tuple[list[_ImageObj], dict[int, int]]:
    """Images on the page, and the drawing order (z) of every object by handle address. The
    lines it draws are added to ``rules``, when given."""
    config = config or ExtractConfig()
    images: list[_ImageObj] = []
    z_of: dict[int, int] = {}
    texts: dict[int, tuple[Box, float]] = {}  # each text object's box and font size, by z
    width, height = view.size
    # Matrices of the enclosing form objects, by nesting level: bounds inside a form are
    # in the form's space.
    form_stack: list[pdfium.PdfMatrix] = []
    for z, obj in enumerate(page.get_objects(max_depth=15)):
        del form_stack[obj.level :]
        z_of[_addr(obj.raw)] = z
        if obj.type == raw.FPDF_PAGEOBJ_FORM:
            form_stack.append(obj.get_matrix())
            continue
        if obj.type == raw.FPDF_PAGEOBJ_TEXT:
            left, bottom, right, top = obj.get_bounds()
            for parent in reversed(form_stack):
                left, bottom, right, top = parent.on_rect(left, bottom, right, top)
            size = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(obj.raw, ctypes.byref(size))
            matrix = obj.get_matrix()
            for parent in reversed(form_stack):
                matrix = matrix.multiply(parent)
            texts[z] = (
                view.box(left, bottom, right, top),
                size.value * math.hypot(matrix.c, matrix.d),
            )
            continue
        if obj.type == raw.FPDF_PAGEOBJ_PATH and rules is not None:
            _add_path(rules, obj, view, form_stack)
            continue
        if obj.type != raw.FPDF_PAGEOBJ_IMAGE or not isinstance(obj, pdfium.PdfImage):
            continue
        left, bottom, right, top = obj.get_bounds()
        for parent in reversed(form_stack):
            left, bottom, right, top = parent.on_rect(left, bottom, right, top)
        full = view.box(left, bottom, right, top)
        box = _clip(full, width, height)
        w, h = ctypes.c_uint(), ctypes.c_uint()
        px = (0, 0)
        if raw.FPDFImageObj_GetImagePixelSize(obj.raw, ctypes.byref(w), ctypes.byref(h)):
            px = (w.value, h.value)
        images.append(
            _ImageObj(
                obj=obj,
                z=z,
                box=box,
                on_page=_area(box) > 0,
                pixel_size=px,
                digest=_image_digest(obj, z),
            )
        )
    images = [
        dataclasses.replace(img, shadow=True) if _is_shadow(img, texts, config) else img
        for img in images
    ]
    return images, z_of


def _is_shadow(img: _ImageObj, texts: dict[int, tuple[Box, float]], config: ExtractConfig) -> bool:
    """True if the picture is the shadow (or glow) of the text drawn right after it: that
    text object lies inside it, at most ``shadow_margin_em`` of its font size from each edge.
    PowerPoint saves a text shadow as a blurred picture of the same text, drawn just before
    the text; it can reach over the end of the text before, which is not hidden by it. The
    text object's box is only its ink (a dash is a thin bar, a space has no size), so the
    margin is measured in font sizes."""
    found = texts.get(img.z + 1)
    if found is None or not img.on_page:
        return False
    text, size = found
    reach = config.shadow_margin_em * max(size, 1.0)
    slack = config.cover_slack_pt
    return _contains(img.box, text, slack) and all(
        margin <= reach
        for margin in (
            text[0] - img.box[0],
            text[1] - img.box[1],
            img.box[2] - text[2],
            img.box[3] - text[3],
        )
    )


def _image_digest(obj: pdfium.PdfImage, z: int) -> str:
    n = raw.FPDFImageObj_GetImageDataRaw(obj.raw, None, 0)
    if n <= 0:
        return hashlib.sha1(f"empty:{z}".encode()).hexdigest()
    buf = ctypes.create_string_buffer(n)
    raw.FPDFImageObj_GetImageDataRaw(obj.raw, buf, n)
    return hashlib.sha1(buf.raw).hexdigest()


# --- Characters and lines --------------------------------------------------------------


@dataclass
class _Char:
    text: str
    box: Box  # loose box (advance width by ascent to descent), for layout
    size: float
    font: str
    bold: bool
    rgba: tuple[int, int, int, int]
    angle: int
    z: int
    hidden: bool
    space_before: bool  # a real space, or a PDFium line break, came before it
    origin: tuple[float, float] = (0.0, 0.0)  # where its baseline starts, on the page
    real_space: bool = False  # a real space came before it (not only a line break)
    script: bool = False  # a sub- or superscript (``scripts``)
    covered: bool = False  # hidden under an image drawn on top of it (not invisible)


# What one drawn glyph is known by: its text object, its box and where it starts.
_GlyphKey = tuple[int, Box, tuple[float, float]]


@dataclass(eq=False)  # compared by identity: two segments can hold equal characters
class _Segment:
    chars: list[_Char] = field(default_factory=list)

    @property
    def last(self) -> _Char:
        return self.chars[-1]

    @property
    def box(self) -> Box:
        return _union(c.box for c in self.chars)


def _font_info(tp: Any, i: int) -> tuple[str, bool]:
    flags = ctypes.c_int()
    n = raw.FPDFText_GetFontInfo(tp, i, None, 0, ctypes.byref(flags))
    name = ""
    if n > 0:
        buf = ctypes.create_string_buffer(n)
        raw.FPDFText_GetFontInfo(tp, i, buf, n, ctypes.byref(flags))
        name = _SUBSET_PREFIX.sub("", buf.value.decode("utf-8", "replace"))
    weight = raw.FPDFText_GetFontWeight(tp, i)
    lowered = name.lower()
    bold = (
        weight >= _BOLD_WEIGHT
        or any(w in lowered for w in ("bold", "black", "heavy"))
        or _TEX_BOLD.match(name) is not None
    )
    return name, bold


@dataclass(frozen=True)
class _Run:
    """What every character of one text object shares: one PDFium call each, not one for every
    character."""

    size: float
    font: str
    bold: bool
    rgba: tuple[int, int, int, int]
    angle: int
    z: int
    invisible: bool


def _run_style(tp: Any, i: int, obj: Any, z: int, view: _View) -> _Run:
    """The style of the text object ``obj``, read from its character ``i``."""
    matrix = raw.FS_MATRIX()
    size, angle = float(raw.FPDFText_GetFontSize(tp, i)), 0.0
    if raw.FPDFText_GetMatrix(tp, i, ctypes.byref(matrix)):
        size *= math.hypot(matrix.c, matrix.d)
        angle = math.degrees(math.atan2(matrix.b, matrix.a))
    font, bold = _font_info(tp, i)
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    rgba = (0, 0, 0, 255)
    if raw.FPDFText_GetFillColor(
        tp, i, ctypes.byref(r), ctypes.byref(g), ctypes.byref(b), ctypes.byref(a)
    ):
        rgba = (r.value, g.value, b.value, a.value)
    mode = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0
    return _Run(
        size=round(size * 2) / 2,
        font=font,
        bold=bold,
        rgba=rgba,
        angle=round(angle - view.rotation) % 360,
        z=z,
        invisible=mode in _INVISIBLE_MODES or rgba[3] == 0,
    )


def _collect_chars(
    textpage: pdfium.PdfTextPage,
    view: _View,
    z_of: dict[int, int],
    images: list[_ImageObj],
    config: ExtractConfig,
) -> list[_Char]:
    tp = textpage.raw
    chars: list[_Char] = []
    glyphs: list[_GlyphKey] = []  # the glyph each character was drawn with
    space_before = real_space = False
    runs: dict[int, _Run] = {}  # by the address of the text object
    count = raw.FPDFText_CountChars(tp)
    skip = False
    for i in range(count):
        if skip:  # the low half of a surrogate pair, already joined to the high half
            skip = False
            continue
        code = raw.FPDFText_GetUnicode(tp, i)
        generated = bool(raw.FPDFText_IsGenerated(tp, i))
        if code in (0x0D, 0x0A):
            space_before = True
            continue
        if code == _HYPHEN_MARKER:
            code = ord("-")
        # PDFium reports characters beyond U+FFFF (math letters such as U+1D436) as two UTF-16
        # halves at consecutive indexes.
        if 0xD800 <= code <= 0xDBFF and i + 1 < count:
            low = raw.FPDFText_GetUnicode(tp, i + 1)
            if 0xDC00 <= low <= 0xDFFF:
                code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                skip = True
        text = chr(code)
        if 0xD800 <= code <= 0xDFFF:
            continue  # an unpaired half is not a character and cannot be stored as UTF-8
        if text.isspace() or code < 0x20 or code in (0xFFFE, 0xFFFF):
            space_before = space_before or (text.isspace() and not generated)
            real_space = real_space or (text.isspace() and not generated)
            continue
        if generated:
            continue

        loose = raw.FS_RECTF()
        if not raw.FPDFText_GetLooseCharBox(tp, i, ctypes.byref(loose)):
            continue
        box = view.box(loose.left, loose.bottom, loose.right, loose.top)
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        raw.FPDFText_GetCharBox(
            tp, i, ctypes.byref(left), ctypes.byref(right), ctypes.byref(bottom), ctypes.byref(top)
        )
        tight = view.box(left.value, bottom.value, right.value, top.value)
        x, y = ctypes.c_double(), ctypes.c_double()
        raw.FPDFText_GetCharOrigin(tp, i, ctypes.byref(x), ctypes.byref(y))
        origin = view.box(x.value, y.value, x.value, y.value)[:2]

        obj = raw.FPDFText_GetTextObject(tp, i)
        key = _addr(obj)
        run = runs.get(key) if obj else None
        if run is None:
            run = runs[key] = _run_style(tp, i, obj, z_of.get(key, -1) if obj else -1, view)
        if 0xF020 <= code <= 0xF0FF:
            text = pdf_symbol(code, run.font)

        covered = bool(images) and _is_covered(tight, run.z, images, config)
        chars.append(
            _Char(
                text=text,
                box=box,
                size=run.size,
                font=run.font,
                bold=run.bold,
                rgba=run.rgba,
                angle=run.angle,
                z=run.z,
                hidden=run.invisible or covered,
                covered=covered and not run.invisible,
                space_before=space_before,
                origin=origin,
                real_space=real_space,
            )
        )
        glyphs.append((key, box, origin))
        space_before = real_space = False
    _share_ligatures(chars, glyphs)
    return _join_slashes(chars)


def _join_slashes(chars: list[_Char]) -> list[_Char]:
    """``chars`` with each "not" slash joined to the sign it is drawn through. LaTeX draws "≠" as
    two glyphs at one spot: a slash, which old fonts report as a "6", then "="."""
    result: list[_Char] = []
    for char in chars:
        slash = result[-1] if result else None
        if (
            slash is not None
            and (slash.text == _SLASH or (slash.text == "6" and _TEX_SYMBOLS.match(slash.font)))
            and math.dist(slash.origin, char.origin) <= 0.05 * max(char.size, 1.0)
            and len(joined := unicodedata.normalize("NFC", char.text + _SLASH)) == 1
        ):
            result[-1] = replace(
                char,
                text=joined,
                space_before=slash.space_before,
                real_space=slash.real_space,
                z=min(slash.z, char.z),
            )
        else:
            result.append(char)
    return result


def _share_ligatures(chars: list[_Char], glyphs: list[_GlyphKey]) -> None:
    """Give each letter of a ligature its own part of the glyph's box, in reading order.

    Only letters of one glyph are touched: the same text object, box and starting point, with
    no space between them. Two letters drawn next to each other never have all of that.
    """
    start = 0
    for end in range(1, len(chars) + 1):
        if end < len(chars) and glyphs[end] == glyphs[start] and not chars[end].space_before:
            continue
        if end - start > 1:
            boxes = _shares(chars[start].box, end - start, chars[start].angle)
            for char, box in zip(chars[start:end], boxes, strict=True):
                char.box = box
        start = end


def _shares(box: Box, count: int, angle: int) -> list[Box]:
    """``box`` cut into ``count`` equal parts along text at ``angle``. The box of a slanted
    glyph is an upright box around it, so there the parts overlap, and only their centres
    move along the text."""
    ux, uy, _, _ = _direction(angle)
    width, height = box[2] - box[0], box[3] - box[1]
    # How far the text can run inside the box, and how much of that goes across and down.
    length = min(size / abs(step) for size, step in ((width, ux), (height, uy)) if abs(step) > 1e-6)
    step_x, step_y = ux * length / count, uy * length / count
    part_w = width - abs(step_x) * (count - 1)
    part_h = height - abs(step_y) * (count - 1)
    left = box[0] if step_x >= 0 else box[2] - part_w
    top = box[1] if step_y >= 0 else box[3] - part_h
    return [
        (left + i * step_x, top + i * step_y, left + i * step_x + part_w, top + i * step_y + part_h)
        for i in range(count)
    ]


def _is_covered(box: Box, z: int, images: list[_ImageObj], config: ExtractConfig) -> bool:
    """True if an image drawn after the character hides it. A text's shadow hides nothing."""
    if _area(box) <= 0:
        return False
    return any(
        img.z > z
        and img.on_page
        and not img.shadow
        and _contains(img.box, box, config.cover_slack_pt)
        for img in images
    )


@functools.cache
def _direction(angle: int) -> tuple[float, float, float, float]:
    """Unit vectors along and across the text for a counter-clockwise angle, in top-left
    page coordinates (y grows downwards)."""
    if angle == 0:
        return 1.0, 0.0, 0.0, 1.0
    rad = math.radians(angle)
    return math.cos(rad), -math.sin(rad), math.sin(rad), math.cos(rad)


def _same_line(prev: _Char | _Segment, nxt: _Char | _Segment, max_gap_em: float) -> bool:
    """True if ``nxt`` follows ``prev`` on the same line, at most ``max_gap_em`` away."""
    first = prev.last if isinstance(prev, _Segment) else prev
    second = nxt.chars[0] if isinstance(nxt, _Segment) else nxt
    turn = abs(first.angle - second.angle) % 360
    if first.hidden != second.hidden or min(turn, 360 - turn) > 1:
        return False
    a_box = prev.box
    b_box = nxt.box
    ux, uy, nx, ny = _direction(first.angle)
    size = max(first.size, second.size, 1.0)
    if first.angle % 90:
        # Diagonal text (a watermark): a turned glyph's loose box is an upright box around
        # it, which overlaps its neighbours, so compare the centres of the two glyphs.
        dx = (second.box[0] + second.box[2] - first.box[0] - first.box[2]) / 2
        dy = (second.box[1] + second.box[3] - first.box[1] - first.box[3]) / 2
        along, across = dx * ux + dy * uy, dx * nx + dy * ny
        return 0 < along <= (max_gap_em + 1) * size and abs(across) <= 0.5 * size
    gap = _project(b_box, ux, uy)[0] - _project(a_box, ux, uy)[1]
    if not -0.5 * size <= gap <= max_gap_em * size:
        return False
    a0, a1 = _project(first.box, nx, ny)
    b0, b1 = _project(second.box, nx, ny)
    overlap = min(a1, b1) - max(a0, b0)
    return overlap >= 0.5 * min(a1 - a0, b1 - b0)


def _segment(chars: list[_Char], config: ExtractConfig) -> list[_Segment]:
    segments: list[_Segment] = []
    for char in chars:
        if segments and _same_line(segments[-1].last, char, config.split_gap_em):
            segments[-1].chars.append(char)
        else:
            segments.append(_Segment([char]))
    for i, seg in enumerate(segments):
        # Word's second kind of bullet is the letter "o" in Courier New, set off by a tab.
        # Kept as it is, it would be a word ("o Simple").
        first, other = seg.chars[0], segments[i + 1 : i + 2]
        follows = seg.chars[1:2] or [s.chars[0] for s in other]
        if (
            first.text == "o"
            and first.font.lower().startswith("courier")
            and follows
            and not follows[0].font.lower().startswith("courier")
            and follows[0].box[0] - first.box[2] >= _TIGHT_GAP_EM * first.size
        ):
            first.text = "\u25e6"
    return _attach_scripts(_merge_labels(segments, config))


def _merge_labels(segments: list[_Segment], config: ExtractConfig) -> list[_Segment]:
    """Join a bullet or number set off by a tab to the text on its right."""
    result = list(segments)
    for seg in segments:
        if seg not in result or not _LABEL.match(_text(seg.chars)):
            continue
        partners = [
            other
            for other in result
            if other is not seg and _same_line(seg, other, config.label_gap_em)
        ]
        if partners:
            ux, uy, _, _ = _direction(seg.last.angle)
            partner = min(partners, key=lambda s: _project(s.box, ux, uy)[0])
            partner.chars[0].space_before = True
            seg.chars.extend(partner.chars)
            result.remove(partner)
    return result


# --- Sub- and superscripts (``scripts``) ---------------------------------------------------


def _glyphs(chars: list[_Char]) -> list[Glyph]:
    """The characters in their line's own coordinates (see ``scripts.Glyph``)."""
    ux, uy, nx, ny = _direction(chars[0].angle)
    result = []
    for c in chars:
        left, right = _project(c.box, ux, uy)
        baseline = c.origin[0] * nx + c.origin[1] * ny
        result.append(Glyph(c.text, left, right, baseline, c.size, c.real_space))
    return result


def _upright(seg: _Segment) -> bool:
    """Text at a right angle: scripts are only looked for there, not in a diagonal
    watermark."""
    return seg.chars[0].angle % 90 == 0


class _Pieces:
    """Segments with their box, largest size and glyphs worked out once: the script steps
    compare every small piece with the lines near it, and a segment's box is a union over
    its characters."""

    def __init__(self, segments: list[_Segment]) -> None:
        self.segments = [seg for seg in segments if _upright(seg)]
        self._merged: set[int] = set()  # segments put into another one
        self._box: dict[int, Box] = {}
        self._size: dict[int, float] = {}
        self._glyphs: dict[int, list[Glyph]] = {}
        for seg in self.segments:
            self.changed(seg)

    def changed(self, seg: _Segment) -> None:
        self._box[id(seg)] = seg.box
        self._size[id(seg)] = max(c.size for c in seg.chars)
        self._glyphs.pop(id(seg), None)

    def merge(self, seg: _Segment, into: _Segment, at: int) -> None:
        """Put ``seg``'s characters into ``into`` before index ``at``."""
        into.chars[at:at] = seg.chars
        self._merged.add(id(seg))
        self.changed(into)

    def merged(self, seg: _Segment) -> bool:
        return id(seg) in self._merged

    def box(self, seg: _Segment) -> Box:
        return self._box[id(seg)]

    def size(self, seg: _Segment) -> float:
        return self._size[id(seg)]

    def glyphs(self, seg: _Segment) -> list[Glyph]:
        if id(seg) not in self._glyphs:
            self._glyphs[id(seg)] = _glyphs(seg.chars)
        return self._glyphs[id(seg)]

    def nearby(self, skip: tuple[_Segment, ...], box: Box, angle: int, reach: float) -> list[Glyph]:
        """Glyphs of the other segments at ``angle`` less than ``reach`` from ``box`` (each
        in its own segment's coordinates, which are the same for one angle)."""
        return [
            g
            for seg in self.segments
            if seg not in skip
            and not self.merged(seg)
            and seg.chars[0].angle == angle
            and _near(box, self.box(seg), reach)
            for g in self.glyphs(seg)
        ]


def _attach_scripts(segments: list[_Segment]) -> list[_Segment]:
    """Put a sub- or superscript that was split off its line back into it: one stacked on
    another script (they overlap too little to be read as one line), or drawn out of order."""
    pieces = _Pieces(segments)
    ratio = ScriptConfig().size_ratio
    largest = max((pieces.size(seg) for seg in pieces.segments), default=0.0)
    for stray in pieces.segments:
        first = stray.chars[0]
        if pieces.size(stray) >= largest:
            continue  # holds a character of the page's largest size: not a script
        for line in pieces.segments:
            # A script is smaller than its base, which is no larger than the line's largest.
            size = pieces.size(line)
            if (
                line is stray
                or pieces.merged(line)
                or first.size > ratio * size
                or line.chars[0].angle != first.angle
                or line.chars[0].hidden != first.hidden
                or not _near(pieces.box(line), pieces.box(stray), size)
            ):
                continue
            others = pieces.nearby((line, stray), pieces.box(stray), first.angle, size)
            at = attach_point(pieces.glyphs(line), pieces.glyphs(stray), others)
            if at is not None:
                pieces.merge(stray, line, at)
                break
    return [seg for seg in segments if not pieces.merged(seg)]


def _near(a: Box, b: Box, size: float) -> bool:
    """True if the boxes touch or are less than ``size`` apart."""
    return a[0] - size < b[2] and b[0] - size < a[2] and a[1] - size < b[3] and b[1] - size < a[3]


def _apply_scripts(segments: list[_Segment]) -> None:
    """Turn each segment's sub- and superscripts into Unicode where they have a form, and
    drop the space PDFium's line break put around them (``scripts``)."""
    pieces = _Pieces(segments)
    for seg in pieces.segments:
        if len({c.size for c in seg.chars}) < 2:
            continue  # all one size: nothing is smaller than the main text
        glyphs = pieces.glyphs(seg)
        if not any(find(glyphs)):
            continue  # no scripts even before fractions over two lines are ruled out
        size = pieces.size(seg)
        others = pieces.nearby((seg,), pieces.box(seg), seg.chars[0].angle, size)
        marks = find(glyphs, others)
        if not any(marks):
            continue
        texts = render([c.text for c in seg.chars], marks)
        for k, (char, text) in enumerate(zip(seg.chars, texts, strict=True)):
            char.text = text
            char.script = bool(marks[k])
            if marks[k] or (k and marks[k - 1]):
                # Going up to a script and back down makes PDFium report a line break,
                # which is not a space.
                char.space_before = char.real_space


def _text(chars: list[_Char], word_gap_em: float = 0.2) -> str:
    """The characters' text, with word spaces rebuilt from the gaps between them.

    Letter-spaced text has wide gaps between every letter, so a gap only counts as a space
    if it is wider than the line's usual gap by ``word_gap_em``.
    """
    if not chars:
        return ""
    parts = []
    for char, space in zip(chars, _spaces(chars, word_gap_em), strict=True):
        if space:
            parts.append(" ")
        parts.append(char.text)
    return "".join(parts)


def _spaces(chars: list[_Char], word_gap_em: float = 0.2) -> list[bool]:
    """For each character, whether a word space comes before it (see ``_text``). Never
    before the first."""
    if not chars:
        return []
    ux, uy, _, _ = _direction(chars[0].angle)
    gaps = [
        _project(b.box, ux, uy)[0] - _project(a.box, ux, uy)[1]
        for a, b in itertools.pairwise(chars)
    ]
    # Letters only: a formula has a space round most of its signs ("a = b = 0").
    inside = [
        gap
        for gap, (a, b) in zip(gaps, itertools.pairwise(chars), strict=True)
        if a.text.isalpha() and b.text.isalpha()
    ]
    usual = max(0.0, statistics.median(inside)) if len(inside) >= 3 else 0.0
    # LaTeX draws no spaces, and a tight justified line has narrow ones. Its letters touch, so
    # there a smaller gap is a space for sure.
    if (
        (len(inside) >= 3 or any(c.text in _MATHS_SIGNS for c in chars))
        and usual <= _TOUCHING_EM * chars[0].size
        and not any(c.real_space for c in chars)
    ):
        word_gap_em = min(word_gap_em, _TIGHT_GAP_EM)
    return [False] + [
        char.space_before or gap > usual + word_gap_em * char.size
        for char, gap in zip(chars[1:], gaps, strict=True)
    ]


def _dominant[T](values: Iterable[T]) -> T:
    return Counter(values).most_common(1)[0][0]


def _to_line(
    seg: _Segment, page: int, config: ExtractConfig, extra: frozenset[str] = frozenset()
) -> Line:
    """The segment as a line; ``extra``: fonts that count as maths on its page."""
    chars = seg.chars
    # The line's style is its main text's: in "CO₃²⁻" the scripts outnumber it.
    main = [c for c in chars if not c.script] or chars
    r, g, b, a = _dominant(c.rgba for c in main)
    spaces = _spaces(chars, config.word_gap_em)
    letters = (c for c in main if c.text.isalpha() and not _is_maths(c.font, extra))
    head = next(letters, None)
    tail = next(
        (c for c in reversed(main) if c.text.isalpha() and not _is_maths(c.font, extra)), None
    )
    return Line(
        page=page,
        text=_text(chars, config.word_gap_em),
        box=seg.box,
        size=_dominant(c.size for c in main),
        font=_dominant(c.font for c in main),
        bold=_dominant(c.bold for c in main),
        colour=f"#{r:02x}{g:02x}{b:02x}",
        opacity=round(a / 255, 3),
        angle=_dominant(c.angle for c in main),
        z=min(c.z for c in chars),
        maths=formula_spans([c.text for c in chars], [c.font for c in chars], spaces, extra),
        head=_style(head) if head else None,
        tail=_style(tail) if tail else None,
    )


def _is_maths(font: str, extra: frozenset[str]) -> bool:
    return font in extra or is_maths_font(font)


def _style(char: _Char) -> tuple[str, bool, str]:
    r, g, b, _ = char.rgba
    return char.font, char.bold, f"#{r:02x}{g:02x}{b:02x}"


# --- Tables (``grids``) ----------------------------------------------------------------


def _find_tables(
    rules: _Rules, lines: list[Line], segment_of: dict[int, _Segment], config: ExtractConfig
) -> tuple[list[Line], list[Line]]:
    """The page's tables, one line each, and the lines that are in none."""
    tables: list[Line] = []
    for grid in find_grids(rules.across, rules.down):
        inside = [line for line in lines if line.angle == 0 and _middle_in(line.box, grid.box)]
        table = _read_table(grid, inside, segment_of, config)
        if table is not None:
            tables.append(table)
            taken = {id(line) for line in inside}
            lines = [line for line in lines if id(line) not in taken]
    return tables, lines


def _middle_in(box: Box, outer: Box) -> bool:
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] <= x <= outer[2] and outer[1] <= y <= outer[3]


def _read_table(
    grid: Grid, lines: list[Line], segment_of: dict[int, _Segment], config: ExtractConfig
) -> Line | None:
    """The table with the text of ``lines`` in its cells, or None if it is none after all:
    its cells are mostly empty, or text runs over its edge."""
    cells: list[list[tuple[Box, str, bool, str]]] = [[] for _ in grid.cells]
    for line in lines:
        # A line can run over several narrow cells, as only a wide gap ends it.
        runs: list[tuple[int, list[_Char]]] = []
        chars = segment_of[id(line)].chars
        spaces = _spaces(chars, config.word_gap_em)
        for char, space in zip(chars, spaces, strict=True):
            at = grid.cell_at((char.box[0] + char.box[2]) / 2, (char.box[1] + char.box[3]) / 2)
            if at is None:
                return None
            if runs and runs[-1][0] == at:
                runs[-1][1].append(char)
            elif runs and not space and char.text.isalpha() and runs[-1][1][-1].text.isalpha():
                return None  # a line through a word: a drawing
            else:
                runs.append((at, [char]))
        for at, run in runs:
            text = _text(run, config.word_gap_em).strip()
            if text:
                box = _union(c.box for c in run)
                cells[at].append((box, text, line.bold, line.colour))
    texts = [_cell_text([(box, text) for box, text, _, _ in cell]) for cell in cells]
    if not is_table(grid, texts):
        return None
    # A merged cell's text goes in its first cell. Rows of numbers with no lines between them
    # are rows of their own.
    drawn = [[""] * (len(grid.xs) - 1) for _ in range(len(grid.ys) - 1)]
    stacks: dict[int, dict[int, list[tuple[Box, str]]]] = {}
    for cell, text, found in zip(grid.cells, texts, cells, strict=True):
        drawn[cell.row][cell.column] = text
        if found:
            stacks.setdefault(cell.row, {})[cell.column] = [(box, t) for box, t, _, _ in found]
    rows: list[list[str]] = []
    row_of: list[int] = []  # the grid's row each row comes from
    for r, row in enumerate(drawn):
        for split in _number_rows(stacks.get(r, {}), len(row)) or [row]:
            rows.append(split)
            row_of.append(r)
    looks: dict[int, list[tuple[bool, str]]] = {}
    for cell, found in zip(grid.cells, cells, strict=True):
        looks.setdefault(cell.row, []).extend((bold, colour) for _, _, bold, colour in found)
    # Rows and columns with nothing in them are borders or a margin round the table.
    kept = [r for r, row in enumerate(rows) if any(row)]
    columns = [c for c in range(len(rows[0])) if any(row[c] for row in rows)]
    # A header is set in another style than each row under it.
    styles = [_dominant(looks[r]) for r in sorted({row_of[k] for k in kept}) if looks.get(r)]
    table = Table(
        tuple(tuple(rows[r][c] for c in columns) for r in kept),
        header=styles[0] not in styles[1:],
    )
    common = _dominant((ln.font, ln.size, ln.bold, ln.colour) for ln in lines)
    usual = next(ln for ln in lines if (ln.font, ln.size, ln.bold, ln.colour) == common)
    return replace(
        usual,
        text=" ".join(table.cell_text().split()),
        box=grid.box,
        z=min(line.z for line in lines),
        maths=(),
        head=None,
        tail=None,
        table=table.to_json(),
    )


def _number_rows(cells: dict[int, list[tuple[Box, str]]], width: int) -> list[list[str]]:
    """The rows of a table row that holds a column of numbers in each cell (LaTeX tables often
    have lines only under the header), or [] if it is one row: with words, or not level."""
    stacks = [sorted(cell, key=lambda p: p[0][1]) for cell in cells.values()]
    if len(stacks) < 2 or len(stacks[0]) < 2 or len({len(s) for s in stacks}) > 1:
        return []
    for level in zip(*stacks, strict=True):
        tops = [box[1] for box, _ in level]
        if max(tops) - min(tops) > 0.5 * (level[0][0][3] - level[0][0][1]):
            return []
        if any(len(re.findall(r"[^\W\d_]", text)) > 2 for _, text in level):
            return []
    if not all(any(c.isdigit() for c in stack[0][1]) for stack in stacks):
        return []
    rows = [[""] * width for _ in stacks[0]]
    for column, stack in zip(cells, stacks, strict=True):
        for row, (_, text) in zip(rows, stack, strict=True):
            row[column] = text
    return rows


def _cell_text(pieces: list[tuple[Box, str]]) -> str:
    """The text of a cell: its lines from the top down, joined as one paragraph, but a point
    of a list starts a line of its own."""
    rows: list[list[tuple[Box, str]]] = []
    for piece in sorted(pieces, key=lambda p: ((p[0][1] + p[0][3]) / 2, p[0][0])):
        middle = (piece[0][1] + piece[0][3]) / 2
        if rows and middle < rows[-1][0][0][3]:
            rows[-1].append(piece)
        else:
            rows.append([piece])
    text = ""
    for row in rows:
        words = " ".join(t for _, t in sorted(row, key=lambda p: p[0][0]))
        point = _LABEL.match(words.split()[0]) is not None and " " in words
        text += ("\n" if point else " ") + words if text else words
    return text


# --- Images ----------------------------------------------------------------------------


def _is_decorative(img: _ImageObj, config: ExtractConfig) -> bool:
    w, h = img.box[2] - img.box[0], img.box[3] - img.box[1]
    return (
        not img.on_page
        or max(w, h) < config.min_image_side_pt
        or min(w, h) < config.min_image_thickness_pt
        or min(img.pixel_size) < config.min_image_pixels
    )


def _save_image(img: _ImageObj, image_dir: Path | None, writer: ImageWriter) -> Path | None:
    """The file the picture is saved to. It is decoded now (PDFium) and handed to
    ``writer``, which turns it into a PNG file in the background."""
    if image_dir is None:
        return None
    path = image_dir / f"{img.digest[:16]}.png"
    if path in writer or path.exists():
        return path
    pixels = _png_pixels(img.obj)
    if pixels is None:
        return None
    image_dir.mkdir(parents=True, exist_ok=True)
    writer.submit(path, pixels.png)
    return path


def _png_pixels(obj: pdfium.PdfImage) -> _Pixels | None:
    """The pixels to save the image with, at its own pixel size; None if PDFium cannot
    decode it.

    The plain decode ignores the image's mask (SMask), so transparent areas would come out
    black. PDFium's rendered copy applies the mask and keeps the alpha channel, but can be a
    pixel larger, with a partly transparent edge from rounding. So the rendered copy is used
    when it shows transparency inside that edge, and the plain pixels otherwise.
    """
    rendered = _pixels(obj, render=True)
    if rendered is not None and rendered.mode == "RGBA" and _has_inner_transparency(rendered):
        return rendered
    plain = _pixels(obj, render=False)
    return plain if plain is not None else rendered


@dataclass(frozen=True)
class _Pixels:
    """Pixels as PDFium decoded them, rows top to bottom with no padding. ``data`` is in
    PDFium's order (gray, BGR, BGRx or BGRA: ``channels`` bytes a pixel); ``mode`` is what
    ``rgb()`` turns it into. The alpha byte is in the same place in BGRA and RGBA."""

    width: int
    height: int
    mode: PngMode
    channels: int
    data: bytes

    def rgb(self) -> bytes:
        """``data`` in ``mode``'s order (L, RGB or RGBA)."""
        if self.mode == "L":
            return self.data
        return bgr_to_rgb(self.data, self.channels, keep_alpha=self.mode == "RGBA")

    def png(self) -> bytes:
        return encode_png(self.width, self.height, self.mode, self.rgb())


def _pixels(obj: pdfium.PdfImage, render: bool) -> _Pixels | None:
    try:
        bitmap = obj.get_bitmap(render=render)
    except pdfium.PdfiumError:
        return None
    # The bitmap belongs to PDFium; pypdfium2 frees it, so it is not closed here.
    return _bitmap_pixels(bitmap)


def _bitmap_pixels(bitmap: pdfium.PdfBitmap) -> _Pixels | None:
    """A bitmap's pixels with any row padding dropped; None for a format not handled."""
    channels = {
        raw.FPDFBitmap_Gray: 1,
        raw.FPDFBitmap_BGR: 3,
        raw.FPDFBitmap_BGRx: 4,
        raw.FPDFBitmap_BGRA: 4,
    }.get(bitmap.format)
    if channels is None or bitmap.rev_byteorder:
        return None
    width, height, stride = bitmap.width, bitmap.height, bitmap.stride
    if width <= 0 or height <= 0:
        return None
    buffer = bytes(bitmap.buffer)
    row = width * channels
    if stride == row:
        data = buffer[: row * height]
    else:  # rows padded to a multiple of 4 bytes: drop the padding
        view = memoryview(buffer)
        data = b"".join(view[y * stride : y * stride + row] for y in range(height))
    if channels == 1:
        return _Pixels(width, height, "L", 1, data)
    mode: PngMode = "RGBA" if bitmap.format == raw.FPDFBitmap_BGRA else "RGB"
    return _Pixels(width, height, mode, channels, data)


def _has_inner_transparency(pixels: _Pixels) -> bool:
    """True if any RGBA pixel not on the outer one-pixel edge is less than opaque."""
    width, height = pixels.width, pixels.height
    alpha = pixels.data[3::4]
    if width <= 2 or height <= 2:
        return alpha.count(255) != len(alpha)
    for y in range(1, height - 1):
        inner = alpha[y * width + 1 : (y + 1) * width - 1]
        if inner.count(255) != len(inner):
            return True
    return False


def _plain_share(obj: pdfium.PdfImage) -> float:
    """Share of the inside of the picture that is exactly its main colour: 1.0 for a flat
    fill such as a blank card panel. The outer edge is left out, where a panel has its
    shadow, border and rounded corners. 0.0 if PDFium cannot decode it."""
    pixels = _pixels(obj, render=False)
    if pixels is None:
        return 0.0
    channels = len(pixels.mode)  # "L", "RGB" or "RGBA"
    data = pixels.rgb()
    short = min(pixels.width, pixels.height)
    x0, x1 = _inner(pixels.width, short)
    y0, y1 = _inner(pixels.height, short)
    row = pixels.width * channels
    inside = b"".join(
        data[y * row + x0 * channels : y * row + x1 * channels] for y in range(y0, y1)
    )
    if not inside:
        return 0.0
    # The main colour, from a few samples; then every pixel is counted (in C, not Python).
    count = len(inside) // channels
    step = max(count // 1024, 1)
    samples = Counter(inside[i * channels : (i + 1) * channels] for i in range(0, count, step))
    main = samples.most_common(1)[0][0]
    return min(inside.count(main) / count, 1.0)


def _inner(size: int, short: int) -> tuple[int, int]:
    """The middle part of ``size`` pixels: without ``_PLAIN_MARGIN`` of it on each side, or
    ``_PLAIN_SHORT_MARGIN`` of the picture's shorter side if more (a shadow is as deep on a
    long side as on a short one)."""
    margin = int(max(size * _PLAIN_MARGIN, short * _PLAIN_SHORT_MARGIN))
    return margin, max(size - margin, margin + 1)


# --- Pages -----------------------------------------------------------------------------


def _extract_page(
    pdf: pdfium.PdfDocument,
    index: int,
    image_dir: Path | None,
    config: ExtractConfig,
    writer: ImageWriter,
    plain: dict[str, float],
) -> tuple[Page, list[Removed]]:
    number = index + 1
    page = pdf[index]
    try:
        left, bottom, right, top = page.get_cropbox()
        view = _View(left, top, right - left, top - bottom, page.get_rotation() % 360)
        width, height = view.size
        textpage = page.get_textpage()
        try:
            rules = _Rules()
            image_objs, z_of = _collect_objects(page, view, config, rules)
            chars = _collect_chars(textpage, view, z_of, image_objs, config)
        finally:
            textpage.close()

        lines: list[Line] = []
        hidden: list[Line] = []
        covered: set[int] = set()  # id() of hidden lines under a picture (not invisible)
        segment_of: dict[int, _Segment] = {}  # by id() of the line
        segments = _segment(chars, config)
        _apply_scripts(segments)
        extra = document_maths_fonts(c.font for c in chars if c.text.strip())
        for seg in segments:
            line = _to_line(seg, number, config, extra)
            if not line.text.strip():
                continue
            segment_of[id(line)] = seg
            if seg.chars[0].hidden:
                hidden.append(line)
                if all(c.covered for c in seg.chars):
                    covered.add(id(line))
            else:
                lines.append(line)

        tables: list[Line] = []
        if config.tables:
            tables, lines = _find_tables(rules, lines, segment_of, config)

        equations: list[_Equation] = []
        if config.display_equations:
            equations = _find_equations(lines, hidden, covered, segment_of, width, height, config)
        in_equation = {id(line) for eq in equations for line in eq.lines}

        removed: list[Removed] = [
            Removed(line, "hidden_text") for line in hidden if id(line) not in in_equation
        ]
        images: list[Image] = []
        for obj in image_objs:
            decorative = (
                obj.shadow
                or _is_decorative(obj, config)
                or any(_contains(eq.box, obj.box, config.cover_slack_pt) for eq in equations)
            )
            # Only a picture with text on top can be a card panel (build.py), so only those
            # are measured: decoding every scanned page would be slow.
            text_on_top = any(
                line.z > obj.z and _contains(obj.box, line.box, config.cover_slack_pt)
                for line in lines
            )
            if not decorative and text_on_top and obj.digest not in plain:
                plain[obj.digest] = _plain_share(obj.obj)
            image = Image(
                page=number,
                box=obj.box,
                z=obj.z,
                pixel_size=obj.pixel_size,
                digest=obj.digest,
                path=_save_image(obj, image_dir, writer),
                plain_share=plain.get(obj.digest, 0.0),
            )
            if decorative:
                removed.append(Removed(image, "decorative_image"))
            elif _is_covered(obj.box, obj.z, image_objs, config):
                removed.append(Removed(image, "hidden_image"))
            else:
                images.append(image)
        scanned = _is_picture_page(lines + tables, images, width, height, config)
        images, removed = _pictures_of_own_text(images, lines, removed, covered, config)
        lines = [line for line in lines if id(line) not in in_equation] + tables
        images += [_equation_image(page, eq, number, image_dir, writer, config) for eq in equations]
        return (
            Page(
                number=number,
                width=width,
                height=height,
                rotation=view.rotation,
                items=in_reading_order(lines, images, config),
                scanned=scanned,
            ),
            removed,
        )
    finally:
        page.close()


# --- Display equations and pictures of their own text (task 7.3) ------------------------


@dataclass(frozen=True)
class _Equation:
    """A display equation found on the page, to be taken as a picture."""

    lines: tuple[Line, ...]  # its lines, and hidden text under pictures inside it
    box: Box  # with its margin
    caption: str
    z: int


def _maths_line(line: Line, seg: _Segment, config: ExtractConfig) -> MathsLine:
    spaces = _spaces(seg.chars, config.word_gap_em)
    return MathsLine(
        text=line.text,
        box=line.box,
        size=line.size,
        chars=tuple(
            MathsChar(c.text, c.font, space) for c, space in zip(seg.chars, spaces, strict=True)
        ),
    )


def _find_equations(
    lines: list[Line],
    hidden: list[Line],
    covered: set[int],
    segment_of: dict[int, _Segment],
    width: float,
    height: float,
    config: ExtractConfig,
) -> list[_Equation]:
    """The page's display equations (``maths``). Text hidden under a picture inside one (a
    piece of the equation drawn as a picture over its own text) is part of it: the picture
    of the page shows what the student sees, and the text goes in the caption."""
    upright = [line for line in lines if line.angle == 0]
    maths = [_maths_line(line, segment_of[id(line)], config) for line in upright]
    taken: set[int] = set()
    found = []
    for region in find_regions(maths):
        members = [upright[i] for i in region.lines]
        under = [
            line
            for line in hidden
            if id(line) in covered
            and id(line) not in taken
            and line.angle == 0
            and _contains(region.box, line.box, config.cover_slack_pt)
        ]
        taken.update(id(line) for line in under)
        parts = [*members, *under]
        part_lines = [*(maths[i] for i in region.lines)]
        part_lines += [_maths_line(line, segment_of[id(line)], config) for line in under]
        order = maths_reading_order(part_lines, range(len(parts)))
        member_ids = {id(line) for line in members}
        others = [line.box for line in lines if id(line) not in member_ids]
        box = _padded(region.box, others, config.equation_margin_pt, width, height)
        if box[2] - box[0] < 1 or box[3] - box[1] < 1:
            continue
        found.append(
            _Equation(
                lines=tuple(parts[i] for i in order),
                box=box,
                caption=maths_caption(part_lines, order),
                z=min(line.z for line in members),
            )
        )
    return found


def _padded(box: Box, others: list[Box], margin: float, width: float, height: float) -> Box:
    """``box`` with ``margin`` round it, but at most half way to the text beside it, and
    on the page."""
    x0, y0, x1, y1 = box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin
    for other in others:
        if not _intersects((x0, y0, x1, y1), other):
            continue
        if other[3] <= box[1]:
            y0 = max(y0, (other[3] + box[1]) / 2)
        elif other[1] >= box[3]:
            y1 = min(y1, (other[1] + box[3]) / 2)
        elif other[2] <= box[0]:
            x0 = max(x0, (other[2] + box[0]) / 2)
        elif other[0] >= box[2]:
            x1 = min(x1, (other[0] + box[2]) / 2)
    return _clip((x0, y0, x1, y1), width, height)


def _equation_image(
    page: pdfium.PdfPage,
    equation: _Equation,
    number: int,
    image_dir: Path | None,
    writer: ImageWriter,
    config: ExtractConfig,
) -> Image:
    """The equation as an image item: the page drawn at ``equation_scale``, cropped to its
    box, saved like any other picture, with its text as the caption."""
    width, height = float(page.get_width()), float(page.get_height())
    x0, top, x1, bottom = equation.box
    bitmap = page.render(
        scale=config.equation_scale,
        crop=(x0, max(height - bottom, 0.0), max(width - x1, 0.0), top),
    )
    try:
        pixels = _bitmap_pixels(bitmap)
    finally:
        bitmap.close()
    data = pixels.data if pixels is not None else b""
    digest = hashlib.sha1(b"equation:" + data).hexdigest()
    path = None
    if image_dir is not None and pixels is not None:
        path = image_dir / f"{digest[:16]}.png"
        if path not in writer and not path.exists():
            image_dir.mkdir(parents=True, exist_ok=True)
            writer.submit(path, pixels.png)
    return Image(
        page=number,
        box=equation.box,
        z=equation.z,
        pixel_size=(pixels.width, pixels.height) if pixels is not None else (0, 0),
        digest=digest,
        path=path,
        caption=equation.caption,
    )


def _pictures_of_own_text(
    images: list[Image],
    lines: list[Line],
    removed: list[Removed],
    covered: set[int],
    config: ExtractConfig,
) -> tuple[list[Image], list[Removed]]:
    """Give a picture drawn over its own text (an equation picture over the same equation)
    that text as its caption, instead of flagging the text as hidden.

    That is a picture with no visible text on it, over hidden text that spans most of its
    width (``own_text_min_width_share``), and at most a few lines of that text tall
    (``own_text_max_lines``). Any other covered text keeps the rule: removed and flagged."""
    slack = config.cover_slack_pt
    hidden = [
        r
        for r in removed
        if r.reason == "hidden_text" and isinstance(r.item, Line) and id(r.item) in covered
    ]
    used: set[int] = set()
    result = []
    for image in images:
        under = [
            r.item
            for r in hidden
            if isinstance(r.item, Line)
            and id(r) not in used
            and r.item.z < image.z
            and _contains(image.box, r.item.box, slack)
        ]
        if not under or any(_contains(image.box, line.box, slack) for line in lines):
            result.append(image)
            continue
        span = _union(line.box for line in under)
        tallest = max(line.box[3] - line.box[1] for line in under)
        image_width, image_height = image.box[2] - image.box[0], image.box[3] - image.box[1]
        if (
            span[2] - span[0] < config.own_text_min_width_share * image_width
            or image_height > config.own_text_max_lines * tallest
        ):
            result.append(image)
            continue
        ordered = sorted(under, key=lambda line: (line.box[1], line.box[0]))
        caption = " ".join(" ".join(line.text.split()) for line in ordered)
        result.append(dataclasses.replace(image, caption=caption))
        used.update(id(r) for r in hidden if any(r.item is line for line in under))
    return result, [r for r in removed if id(r) not in used]


def _is_picture_page(
    lines: list[Line], images: list[Image], width: float, height: float, config: ExtractConfig
) -> bool:
    """True if the page is only a picture, as a scan is.

    That is a page with images and no visible text, or with a picture covering most of the
    page and no visible text except, outside the picture, in the top or bottom margin band
    (a footer or credit line, which task 2.2 removes). Text hidden under the picture has
    already been removed. A slide title above a large diagram is not in the margin band, so
    that slide is not a picture page.
    """
    if not images:
        return False
    if not lines:
        return True
    big = [img for img in images if _area(img.box) >= config.full_page_share * width * height]
    band = config.margin_band_share * height
    return bool(big) and all(
        not any(_intersects(img.box, line.box) for img in big)
        and (line.box[3] <= band or line.box[1] >= height - band)
        for line in lines
    )


def in_reading_order(
    lines: list[Line], images: list[Image], config: ExtractConfig
) -> tuple[Item, ...]:
    """Lines and images in reading order. An image with visible text drawn on it is a
    background: it does not split columns, and comes just before the first text on it."""
    backgrounds = [
        img
        for img in images
        if any(
            line.z > img.z and _contains(img.box, line.box, config.cover_slack_pt) for line in lines
        )
    ]
    flow: list[Item] = [*lines, *(img for img in images if img not in backgrounds)]
    line_height = statistics.median(ln.box[3] - ln.box[1] for ln in lines) if lines else 0.0
    order = reading_order(
        [item.box for item in flow],
        config.column_gap_pt,
        config.section_gap_lines * line_height if lines else math.inf,
        [img.box for img in backgrounds],
    )
    everything: list[Item] = [*flow, *backgrounds]
    return tuple(everything[i] for i in order)
