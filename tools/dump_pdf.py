"""Spike tool for task 0.3: print what pypdfium2 reports about a PDF.

This is an investigation aid, not production code. It prints, per page:

- every page object in drawing order (``z``: later objects are painted on top),
- every text line with font size, font name, bounding box, rotation, colour, opacity,
  text render mode and the drawing-order index of its text object,
- every image with its position, pixel size and a short hash of its raw data,

then a document summary: a font size histogram, lines and images that repeat across pages,
and text that is invisible or covered by an image or filled shape drawn after it.

Coordinates are in PDF points with the origin at the TOP-left of the page (y grows downwards),
so ``top`` is the distance from the top edge.

Usage::

    uv run python tools/dump_pdf.py FILE.pdf [--pages 1-3,7] [--objects] [--plumber]
    uv run python tools/dump_pdf.py FILE.pdf --summary-only

``--plumber`` also prints pdfplumber's view of the same pages, for comparison.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import math
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as raw

OBJ_TYPES = {
    raw.FPDF_PAGEOBJ_TEXT: "text",
    raw.FPDF_PAGEOBJ_PATH: "path",
    raw.FPDF_PAGEOBJ_IMAGE: "image",
    raw.FPDF_PAGEOBJ_SHADING: "shading",
    raw.FPDF_PAGEOBJ_FORM: "form",
}
RENDER_MODES = {
    0: "fill",
    1: "stroke",
    2: "fill+stroke",
    3: "INVISIBLE",
    4: "fill+clip",
    5: "stroke+clip",
    6: "fill+stroke+clip",
    7: "clip",
}

Box = tuple[float, float, float, float]  # x0, top, x1, bottom (top-left origin)


@dataclass
class PageObj:
    z: int
    kind: str
    level: int
    box: Box
    angle: float = 0.0
    fill: tuple[int, int, int, int] | None = None
    transparent: bool = False
    # text only
    text: str = ""
    font: str = ""
    size: float = 0.0
    mode: int = 0
    # image only
    px: tuple[int, int] = (0, 0)
    digest: str = ""


@dataclass
class Line:
    page: int
    text: str
    box: Box
    sizes: Counter[float] = field(default_factory=Counter)  # effective (as drawn)
    nominal: Counter[float] = field(default_factory=Counter)  # Tf operand only
    fonts: Counter[str] = field(default_factory=Counter)
    colours: Counter[tuple[int, int, int, int]] = field(default_factory=Counter)
    angles: Counter[int] = field(default_factory=Counter)
    zs: set[int] = field(default_factory=set)
    modes: Counter[int] = field(default_factory=Counter)
    covered_by: list[int] = field(default_factory=list)

    @property
    def size(self) -> float:
        return self.sizes.most_common(1)[0][0] if self.sizes else 0.0

    @property
    def font(self) -> str:
        return self.fonts.most_common(1)[0][0] if self.fonts else ""

    @property
    def colour(self) -> tuple[int, int, int, int]:
        return self.colours.most_common(1)[0][0] if self.colours else (0, 0, 0, 0)

    @property
    def angle(self) -> int:
        return self.angles.most_common(1)[0][0] if self.angles else 0

    @property
    def mode(self) -> int:
        return self.modes.most_common(1)[0][0] if self.modes else -1


@dataclass
class PageDump:
    number: int
    width: float
    height: float
    rotation: int
    objects: list[PageObj]
    lines: list[Line]
    annots: int = 0


# --- low-level helpers -------------------------------------------------------------------


def _addr(handle: Any) -> int:
    return ctypes.cast(handle, ctypes.c_void_p).value or 0


def _rgba(fn: Any, *args: Any) -> tuple[int, int, int, int] | None:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    ok = fn(*args, ctypes.byref(r), ctypes.byref(g), ctypes.byref(b), ctypes.byref(a))
    return (r.value, g.value, b.value, a.value) if ok else None


def _font_name(font: Any) -> str:
    if not font:
        return ""
    n = raw.FPDFFont_GetBaseFontName(font, None, 0)
    if n <= 0:
        return ""
    buf = ctypes.create_string_buffer(n)
    raw.FPDFFont_GetBaseFontName(font, buf, n)
    return buf.value.decode("utf-8", "replace")


def _textobj_text(obj: Any, textpage: Any) -> str:
    n = raw.FPDFTextObj_GetText(obj, textpage, None, 0)
    if n <= 2:
        return ""
    buf = ctypes.create_string_buffer(n)
    raw.FPDFTextObj_GetText(obj, textpage, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)), n)
    return buf.raw[: n - 2].decode("utf-16-le", "replace")


def _matrix_angle(m: pdfium.PdfMatrix) -> float:
    a, b, _c, _d, _e, _f = m.get()
    return math.degrees(math.atan2(b, a))


def _to_top_left(rect: tuple[float, float, float, float], origin: tuple[float, float]) -> Box:
    """PDF rect (origin bottom-left) -> top-left origin. ``origin`` is the crop box's
    (left, top) in unrotated page space: pdfium reports object and character boxes there,
    ignoring /Rotate."""
    left, bottom, right, top = rect
    ox, oy = origin
    return (left - ox, oy - top, right - ox, oy - bottom)


def _contains(outer: Box, inner: Box, slack: float = 1.0) -> bool:
    return (
        outer[0] - slack <= inner[0]
        and outer[1] - slack <= inner[1]
        and outer[2] + slack >= inner[2]
        and outer[3] + slack >= inner[3]
    )


def _area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


# --- extraction --------------------------------------------------------------------------


def _collect_objects(
    page: pdfium.PdfPage, textpage: pdfium.PdfTextPage, origin: tuple[float, float]
) -> tuple[list[PageObj], dict[int, int]]:
    """Walk page objects in drawing order, recursing into forms; map handle -> z."""
    objs: list[PageObj] = []
    z_of: dict[int, int] = {}
    # Matrices of the enclosing form objects, by nesting level, to map nested bounds to page.
    form_stack: list[pdfium.PdfMatrix] = []
    for z, obj in enumerate(page.get_objects(max_depth=15)):
        del form_stack[obj.level :]
        kind = OBJ_TYPES.get(obj.type, f"type{obj.type}")
        z_of[_addr(obj.raw)] = z
        left, bottom, right, top = obj.get_bounds()
        mat = obj.get_matrix()
        angle = _matrix_angle(mat)
        for parent in reversed(form_stack):
            left, bottom, right, top = parent.on_rect(left, bottom, right, top)
            angle += _matrix_angle(parent)
        po = PageObj(
            z=z,
            kind=kind,
            level=obj.level,
            box=_to_top_left((left, bottom, right, top), origin),
            angle=round(angle, 1),
            fill=_rgba(raw.FPDFPageObj_GetFillColor, obj.raw),
            transparent=bool(raw.FPDFPageObj_HasTransparency(obj.raw)),
        )
        if kind == "path":
            fillmode, stroke = ctypes.c_int(), ctypes.c_int()
            raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fillmode), ctypes.byref(stroke))
            if fillmode.value == raw.FPDF_FILLMODE_NONE:
                po.fill = None  # stroke only: GetFillColor still reports a colour
        if kind == "text":
            po.text = _textobj_text(obj.raw, textpage.raw)
            po.font = _font_name(raw.FPDFTextObj_GetFont(obj.raw))
            size = ctypes.c_float()
            if raw.FPDFTextObj_GetFontSize(obj.raw, ctypes.byref(size)):
                po.size = round(size.value, 2)
            po.mode = raw.FPDFTextObj_GetTextRenderMode(obj.raw)
        elif kind == "image":
            w, h = ctypes.c_uint(), ctypes.c_uint()
            if raw.FPDFImageObj_GetImagePixelSize(obj.raw, ctypes.byref(w), ctypes.byref(h)):
                po.px = (w.value, h.value)
            n = raw.FPDFImageObj_GetImageDataRaw(obj.raw, None, 0)
            if n > 0:
                buf = ctypes.create_string_buffer(n)
                raw.FPDFImageObj_GetImageDataRaw(obj.raw, buf, n)
                po.digest = hashlib.sha1(buf.raw).hexdigest()[:10]
        elif kind == "form":
            form_stack.append(mat)
        objs.append(po)
    return objs, z_of


def _effective_size(tp: Any, i: int) -> float:
    """Font size as drawn: the nominal Tf size times the vertical scale of the character's
    full transformation matrix. pdfium's FPDFText_GetFontSize and FPDFTextObj_GetFontSize
    return only the nominal size, which is 1.0 in PDFs that scale text with the matrix."""
    nominal = raw.FPDFText_GetFontSize(tp, i)
    m = raw.FS_MATRIX()
    if not raw.FPDFText_GetMatrix(tp, i, ctypes.byref(m)):
        return float(nominal)
    return float(nominal * math.hypot(m.c, m.d))


def _collect_lines(
    textpage: pdfium.PdfTextPage, page_no: int, origin: tuple[float, float], z_of: dict[int, int]
) -> list[Line]:
    """Group characters into lines using pdfium's own (generated) line breaks."""
    tp = textpage.raw
    lines: list[Line] = []
    chars: list[str] = []
    boxes: list[Box] = []
    cur = Line(page=page_no, text="", box=(0, 0, 0, 0))

    def flush() -> None:
        nonlocal cur, chars, boxes
        text = "".join(chars).strip()
        if text and boxes:
            cur.text = text
            cur.box = (
                min(b[0] for b in boxes),
                min(b[1] for b in boxes),
                max(b[2] for b in boxes),
                max(b[3] for b in boxes),
            )
            lines.append(cur)
        cur = Line(page=page_no, text="", box=(0, 0, 0, 0))
        chars, boxes = [], []

    flags = ctypes.c_int()
    for i in range(raw.FPDFText_CountChars(tp)):
        ch = chr(raw.FPDFText_GetUnicode(tp, i))
        if ch in "\r\n":
            flush()
            continue
        chars.append(ch)
        if raw.FPDFText_IsGenerated(tp, i) or ch.isspace():
            continue
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        raw.FPDFText_GetCharBox(
            tp, i, ctypes.byref(left), ctypes.byref(right), ctypes.byref(bottom), ctypes.byref(top)
        )
        boxes.append(_to_top_left((left.value, bottom.value, right.value, top.value), origin))
        cur.sizes[round(_effective_size(tp, i) * 2) / 2] += 1
        cur.nominal[round(raw.FPDFText_GetFontSize(tp, i) * 2) / 2] += 1
        n = raw.FPDFText_GetFontInfo(tp, i, None, 0, ctypes.byref(flags))
        if n > 0:
            buf = ctypes.create_string_buffer(n)
            raw.FPDFText_GetFontInfo(tp, i, buf, n, ctypes.byref(flags))
            cur.fonts[buf.value.decode("utf-8", "replace")] += 1
        rgba = _rgba(raw.FPDFText_GetFillColor, tp, i)
        if rgba:
            cur.colours[rgba] += 1
        ang = raw.FPDFText_GetCharAngle(tp, i)
        if ang >= 0:
            cur.angles[round(math.degrees(ang)) % 360] += 1
        obj = raw.FPDFText_GetTextObject(tp, i)
        if obj:
            z = z_of.get(_addr(obj))
            if z is not None:
                cur.zs.add(z)
            cur.modes[raw.FPDFTextObj_GetTextRenderMode(obj)] += 1
    flush()
    return lines


def _mark_covered(lines: list[Line], objs: list[PageObj]) -> None:
    """A line is covered if an opaque image or filled path drawn later contains its box."""
    covers = [
        o
        for o in objs
        if o.kind == "image"
        or (o.kind == "path" and o.fill is not None and o.fill[3] == 255 and _area(o.box) > 0)
    ]
    for line in lines:
        if not line.zs:
            continue
        first_z = min(line.zs)
        for o in covers:
            if o.z > first_z and _contains(o.box, line.box):
                line.covered_by.append(o.z)


def dump_page(pdf: pdfium.PdfDocument, index: int) -> PageDump:
    page = pdf[index]
    # Unrotated size: every box below is in unrotated page space (see _to_top_left).
    left, bottom, right, top = page.get_cropbox()
    width, height = right - left, top - bottom
    textpage = page.get_textpage()
    objs, z_of = _collect_objects(page, textpage, (left, top))
    lines = _collect_lines(textpage, index + 1, (left, top), z_of)
    _mark_covered(lines, objs)
    annots = raw.FPDFPage_GetAnnotCount(page.raw)
    return PageDump(index + 1, width, height, page.get_rotation(), objs, lines, annots)


# --- printing ----------------------------------------------------------------------------


def _fmt_box(b: Box) -> str:
    return f"({b[0]:6.1f},{b[1]:6.1f},{b[2]:6.1f},{b[3]:6.1f})"


def _fmt_rgba(c: tuple[int, int, int, int] | None) -> str:
    return "-" if c is None else f"#{c[0]:02X}{c[1]:02X}{c[2]:02X} a{c[3]}"


def print_page(p: PageDump, show_objects: bool) -> None:
    kinds = Counter(o.kind for o in p.objects)
    if p.annots:
        kinds["annotation"] = p.annots
    print(
        f"\n=== page {p.number}  {p.width:.0f}x{p.height:.0f}pt unrotated  /Rotate {p.rotation}  "
        + "  ".join(f"{k} {v}" for k, v in sorted(kinds.items()))
    )
    if show_objects:
        print("  -- objects in drawing order (later = on top)")
        for o in p.objects:
            extra = ""
            if o.kind == "text":
                mode = RENDER_MODES.get(o.mode, str(o.mode))
                extra = f" {o.size:5.1f} {o.font[:28]:28} {mode} {o.text[:40]!r}"
            elif o.kind == "image":
                extra = f" px {o.px[0]}x{o.px[1]} {o.digest}"
            print(
                f"  z{o.z:<4} {'  ' * o.level}{o.kind:6} {_fmt_box(o.box)} rot {o.angle:6.1f}"
                f" {_fmt_rgba(o.fill)}{' T' if o.transparent else ''}{extra}"
            )
    print("  -- lines: size font colour rot mode z box text")
    for ln in p.lines:
        flags = []
        if ln.mode == 3:
            flags.append("INVISIBLE")
        if ln.covered_by:
            flags.append(f"COVERED by z{min(ln.covered_by)}")
        if ln.colour[3] < 255:
            flags.append("TRANSLUCENT")
        if ln.angle not in (0, 360):
            flags.append("ROTATED")
        zs = f"z{min(ln.zs)}" if ln.zs else "z?"
        print(
            f"  {ln.size:5.1f} {ln.font[:26]:26} {_fmt_rgba(ln.colour):13} {ln.angle:3d}"
            f" {RENDER_MODES.get(ln.mode, str(ln.mode))[:5]:5} {zs:5} {_fmt_box(ln.box)}"
            f" {ln.text[:70]!r}{'  [' + ', '.join(flags) + ']' if flags else ''}"
        )
    imgs = [o for o in p.objects if o.kind == "image"]
    if imgs:
        print("  -- images")
        page_area = p.width * p.height
        for o in imgs:
            share = _area(o.box) / page_area if page_area else 0
            print(
                f"  z{o.z:<4} {_fmt_box(o.box)} px {o.px[0]}x{o.px[1]} {o.digest}"
                f" covers {share:4.0%} of page"
            )


def _norm(text: str) -> str:
    return re.sub(r"\d+", "#", text.strip().lower())


def print_summary(pages: list[PageDump], n_pages: int) -> None:
    lines = [ln for p in pages for ln in p.lines]
    print(f"\n##### SUMMARY: {len(pages)} of {n_pages} pages, {len(lines)} lines")
    if not lines:
        print("  no text layer on these pages")

    hist: Counter[float] = Counter()
    for ln in lines:
        for size, n in ln.sizes.items():
            hist[size] += n
    total = sum(hist.values()) or 1
    print("\n  font size histogram (characters):")
    for size in sorted(hist, reverse=True):
        print(f"  {size:6.1f} {hist[size]:7d} {'#' * max(1, round(60 * hist[size] / total))}")

    print("\n  line size histogram (lines, by dominant size), with fonts:")
    by_size: dict[float, Counter[str]] = defaultdict(Counter)
    for ln in lines:
        by_size[ln.size][ln.font] += 1
    for size in sorted(by_size, reverse=True):
        fonts = ", ".join(f"{f} x{n}" for f, n in by_size[size].most_common(3))
        print(f"  {size:6.1f} {sum(by_size[size].values()):5d} lines  {fonts}")

    print("\n  text repeated on >= 30% of pages (digits replaced by #):")
    seen: dict[str, set[int]] = defaultdict(set)
    where: dict[str, list[Line]] = defaultdict(list)
    for ln in lines:
        key = _norm(ln.text)
        seen[key].add(ln.page)
        where[key].append(ln)
    min_pages = max(2, math.ceil(0.3 * len(pages)))
    for key, pgs in sorted(seen.items(), key=lambda kv: -len(kv[1])):
        if len(pgs) < min_pages:
            continue
        sample = where[key][0]
        tops = sorted({round(ln.box[1]) for ln in where[key]})
        print(
            f"  {len(pgs):4d} pages  size {sample.size:4.1f} {_fmt_rgba(sample.colour)}"
            f" rot {sample.angle:3d} top {tops[:4]}{'...' if len(tops) > 4 else ''} {key[:60]!r}"
        )

    print("\n  images repeated on >= 30% of pages:")
    img_pages: dict[str, set[int]] = defaultdict(set)
    img_box: dict[str, Box] = {}
    for p in pages:
        for o in p.objects:
            if o.kind == "image" and o.digest:
                img_pages[o.digest].add(p.number)
                img_box.setdefault(o.digest, o.box)
    for digest, pgs in sorted(img_pages.items(), key=lambda kv: -len(kv[1])):
        if len(pgs) >= min_pages:
            print(f"  {len(pgs):4d} pages  {digest} {_fmt_box(img_box[digest])}")

    odd = Counter[str]()
    for ln in lines:
        if ln.mode == 3:
            odd["invisible (render mode 3)"] += 1
        if ln.covered_by:
            odd["covered by a later image or filled shape"] += 1
        if ln.colour[3] < 255:
            odd["translucent fill"] += 1
        if ln.angle not in (0, 360):
            odd["rotated"] += 1
    mismatch = sum(1 for ln in lines if ln.nominal and ln.nominal.most_common(1)[0][0] != ln.size)
    print(f"\n  lines whose nominal Tf size differs from the drawn size: {mismatch}")
    print("  unusual lines:", dict(odd) or "none")
    full = sum(
        1
        for p in pages
        if any(o.kind == "image" and _area(o.box) >= 0.9 * p.width * p.height for o in p.objects)
    )
    print(f"  pages with an image covering >= 90% of the page: {full} of {len(pages)}")


def print_plumber(path: Path, numbers: list[int]) -> None:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        for n in numbers:
            page = pdf.pages[n - 1]
            print(f"\n=== pdfplumber page {n}  {len(page.chars)} chars  {len(page.images)} images")
            for tl in page.extract_text_lines(return_chars=True):
                c = tl["chars"][0]
                print(
                    f"  {c['size']:5.1f} {c['fontname'][:26]:26} upright {c['upright']!s:5}"
                    f" fill {c.get('non_stroking_color')!s:20}"
                    f" ({tl['x0']:6.1f},{tl['top']:6.1f},{tl['x1']:6.1f},{tl['bottom']:6.1f})"
                    f" {tl['text'][:60]!r}"
                )
            for im in page.images:
                print(
                    f"  image ({im['x0']:6.1f},{im['top']:6.1f},{im['x1']:6.1f},"
                    f"{im['bottom']:6.1f}) src {im['srcsize']}"
                )


def parse_pages(spec: str | None, count: int) -> list[int]:
    if not spec:
        return list(range(1, count + 1))
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return [n for n in out if 1 <= n <= count]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--pages", help="e.g. 1-3,7 (default: all)")
    ap.add_argument("--objects", action="store_true", help="list every page object")
    ap.add_argument("--summary-only", action="store_true")
    ap.add_argument("--plumber", action="store_true", help="also print pdfplumber's lines")
    args = ap.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    pdf = pdfium.PdfDocument(args.pdf)
    numbers = parse_pages(args.pages, len(pdf))
    pages = [dump_page(pdf, n - 1) for n in numbers]
    if not args.summary_only:
        for p in pages:
            print_page(p, args.objects)
    print_summary(pages, len(pdf))
    if args.plumber:
        print_plumber(args.pdf, numbers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
