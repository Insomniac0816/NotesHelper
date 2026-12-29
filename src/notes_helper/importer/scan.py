"""Pages that are only a picture: read their text with OCR (task 8.4). Must not import Qt.

``read_scanned_pages`` takes what ``extract()`` found and reads the pages with no visible
text of their own: scans, and pages whose text is covered by a picture. The other pages are
not touched. What it reads becomes ordinary lines, so cleaning and tree building go on as for
any PDF. ``crop_text`` reads the picture inside a crop box.

OCR gives text and boxes, not fonts, so what the tree builder needs is worked out here:

- **Size** is worked out from the ink (``ocr``), to about 10%. So sizes close to each other,
  over the whole PDF, are taken as one size.
- **Bold** is text with clearly thicker strokes than most of the PDF's, Chinese and other
  letters apart.
- **Tilt**: on a page scanned askew, the lines are put back where they would be if it were level.
- **Labels**: a bullet or number found apart from its text is joined to it.
- **Repeats**: a footer misread on a few pages ("All rghts reserved") is given the text it has
  on the others, so the cleaner still knows it as a repeat.

Nothing is dropped silently. Text the model is unsure of, text far smaller than the rest
(inside a screenshot), and text that leans against its page (printed on something in a photo)
is flagged ``uncertain_text``. The picture of a scanned page is flagged
``scanned_page`` once its text is read. It stays in the note when the page has little text (a
photo or a diagram) or a lot of tiny text, or when the PDF has several pages with text of their
own: a page that is one picture there is more likely an infographic than a scan.
"""

from __future__ import annotations

import difflib
import itertools
import math
import statistics
import threading
import unicodedata
from collections import Counter, defaultdict, deque
from collections.abc import Callable, Generator, Iterable, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, wait
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pypdfium2 as pdfium

from notes_helper.importer.cjk import has_cjk
from notes_helper.importer.clean import margin_band
from notes_helper.importer.crop import crop_pixels, crop_scale
from notes_helper.importer.extract import (
    _LABEL,
    _bitmap_pixels,
    _Pixels,
    has_text,
    in_reading_order,
)
from notes_helper.importer.items import (
    Box,
    CleanConfig,
    ExtractConfig,
    ExtractResult,
    Image,
    Line,
    Page,
    Removed,
)
from notes_helper.importer.ocr import OcrText, Reader, pictures_at_once, read_picture
from notes_helper.importer.render import PDFIUM_LOCK

if TYPE_CHECKING:
    from notes_helper.importer.ocr import Pixels

PAGE_SIDE_PX: Final = 2400  # the longer side of a page drawn for reading: about 200 dpi on A4
MAX_SCALE: Final = 4.0  # pixels per point at most, for a very small page
MARGIN_EM: Final = 0.15  # how far a line's box reaches past its text at each end
HALF_LINE_EM: Final = 0.6  # half the height of a line's box, as the extractor makes them
# Strokes this much thicker than usual are bold: other letters, and Chinese characters, whose
# strokes vary less from line to line.
BOLD_RATIO: Final = 1.25
CJK_BOLD_RATIO: Final = 1.15
BOLD_EM: Final = 25.0  # a bold line is a title: one longer than this (font sizes) is not one
NOT_TITLE_ENDS: Final = ("。", "，", "；", "、")  # noqa: RUF001 - nor is one ending so
MIN_TILT: Final = 0.2  # degrees: a page leaning less counts as level
# A page is askew when this much of its long lines lean the same, to this many degrees.
ASKEW_SHARE: Final = 0.75
SAME_TILT: Final = 1.0
LONG_EM: Final = 5.0  # font sizes: a line longer than this shows its tilt well
# Text leaning this many degrees against its page is on something in a photo. Short text can
# measure as leaning when it is level ("Step"), so it is left out only beside longer such text.
LEANING: Final = 5.0
SHORT_TEXT: Final = 4  # characters
BESIDE_EM: Final = 2.5  # how near is beside, in font sizes of the leaning text...
LEVEL_BESIDE_EM: Final = 1.0  # ...and for a piece that measures as level
TINY_SHARE: Final = 0.5  # text smaller than this share of the main size is in a screenshot
MANY_TINY: Final = 5  # with this many such lines, the page keeps its picture
BLANK_CONTRAST: Final = 12  # shades: a row of pixels this even is blank
MIN_INSET_SHARE: Final = 0.03  # of the page height: a thinner blank strip is ignored
SAME_SIZE_RATIO: Final = 1.2  # sizes within this of each other are one size
NEAR_SIZE_RATIO: Final = 1.17  # and so is a size within this of the middle one
MIN_SCORE: Final = 0.5  # text read with less certainty than this is flagged
UPRIGHT_RATIO: Final = 2.0  # taller than wide by this: turned or vertical text, not readable
SCAN_SHARE: Final = 0.9  # a PDF is a scan when this much of it is (one typed cover is allowed)
LITTLE_TEXT: Final = 40  # a scanned page with fewer letters than this keeps its picture
SAME_TEXT: Final = 0.85  # how alike a misread repeat is to the text it should have
SAME_LINE_SHARE: Final = 0.5  # of the smaller height: how much of it two boxes on a line share

WAIT_S: Final = 0.1  # how often a cancel is looked for while pages are being read

OCR_FONT: Final = "OCR"

Check = Callable[[], None]


def _nothing() -> None:
    pass


@dataclass(frozen=True)
class _Found:
    """A line read on a page, in points on the page as shown."""

    text: str
    score: float
    x0: float
    x1: float
    middle: float
    size: float
    stroke: float  # as ``OcrText.stroke``
    tilt: float
    readable: bool  # False for turned or vertical text


def needs_reading(page: Page) -> bool:
    """True for a page with no visible text of its own, or only a picture (a scan)."""
    return page.scanned or not has_text(page)


def read_scanned_pages(
    pdf_path: Path,
    extracted: ExtractResult,
    *,
    reader: Reader = read_picture,
    progress: Callable[[int, int], None] | None = None,
    check: Check = _nothing,
    config: ExtractConfig | None = None,
    clean_config: CleanConfig | None = None,
) -> ExtractResult:
    """``extracted`` with the text of its picture pages read by OCR; those pages have
    ``read`` set. Returned as it is if no page needs reading.

    ``progress(done, total)`` counts only the pages being read. ``check`` is called often and
    stops the reading by raising.
    """
    config = config or ExtractConfig()
    todo = [page for page in extracted.pages if needs_reading(page)]
    if not todo:
        return extracted
    found: dict[int, list[_Found]] = {}
    photos: dict[int, list[_Found]] = {}
    insets: list[tuple[float, float]] = []
    if progress is not None:
        progress(0, len(todo))
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_path)
    try:
        reading = closing(_pictures_read(pdf, todo, reader, check))
        with reading as pictures:
            for done, (page, picture, scale, texts) in enumerate(pictures, start=1):
                read = [_to_found(text, scale) for text in texts]
                read = _levelled(read, page.width / 2, page.height / 2)
                photos[page.number] = in_photo = _in_photos(read)
                found[page.number] = [f for f in read if f not in in_photo]
                if picture is not None:
                    insets.append(_blank_strips(picture, scale))
                if progress is not None:
                    progress(done, len(todo))
    finally:
        with PDFIUM_LOCK:
            pdf.close()
    every = [f for page_found in found.values() for f in page_found]
    look = _Look(_common_sizes(every), _usual_strokes(every))
    inset = _shared_inset(insets, min(page.height for page in todo))
    all_scans = len(todo) >= SCAN_SHARE * len(extracted.pages)
    lines = {page.number: _to_lines(found[page.number], page.number, look, config) for page in todo}
    sure = {n: [line for line, ok in page_lines if ok] for n, page_lines in lines.items()}
    todo = [replace(page, inset=inset) for page in todo]
    sure = _settle_repeats(sure, todo, clean_config or CleanConfig())
    pages: list[Page] = []
    removed = list(extracted.removed)
    for page in extracted.pages:
        if page.number not in found:
            pages.append(page)
            continue
        unsure = [line for line, ok in lines[page.number] if not ok]
        page = replace(page, inset=inset)
        off = [line for line, _ in _to_lines(photos[page.number], page.number, look, config)]
        page, left_out = _read_page(page, sure[page.number], unsure, off, all_scans, config)
        pages.append(page)
        removed.extend(left_out)
    removed.sort(key=lambda r: r.page)
    return ExtractResult(pages=tuple(pages), removed=tuple(removed))


def _pictures_read(
    pdf: Any, pages: Sequence[Page], reader: Reader, check: Check
) -> Generator[tuple[Page, Pixels | None, float, list[OcrText]]]:
    """Each of ``pages`` in order, with its picture, its scale and the text read from it.

    The app's own reader reads a few pages side by side (``pictures_at_once``), which uses the
    processor better than one page on all of it. Pages are drawn here, one at a time as PDFium
    needs, and only one more than are being read are held. ``check`` is called on this thread
    alone, also while it waits; when it raises, the pages being read stop too.
    """
    at_once = pictures_at_once() if reader is read_picture else 1
    if at_once == 1 or len(pages) == 1:
        for page in pages:
            check()
            picture, scale = _draw_page(pdf, page)
            yield page, picture, scale, [] if picture is None else reader(picture, check)
        return
    stopped = threading.Event()

    def stop() -> None:
        if stopped.is_set():
            raise CancelledError

    waiting: deque[tuple[Page, Pixels | None, float, Future[list[OcrText]] | None]] = deque()

    def first() -> tuple[Page, Pixels | None, float, list[OcrText]]:
        page, picture, scale, reading = waiting.popleft()
        while reading is not None:
            check()
            if wait([reading], timeout=WAIT_S).done:
                return page, picture, scale, reading.result()
        return page, picture, scale, []

    with ThreadPoolExecutor(at_once, thread_name_prefix="ocr") as pool:
        try:
            for page in pages:
                check()
                picture, scale = _draw_page(pdf, page)
                reading = None if picture is None else pool.submit(reader, picture, stop)
                waiting.append((page, picture, scale, reading))
                if len(waiting) > at_once:
                    yield first()
            while waiting:
                yield first()
        finally:
            stopped.set()  # after an error or a cancel: the pool waits for its threads to end


def crop_text(
    pdf_path: Path,
    number: int,
    box: Box,
    *,
    reader: Reader = read_picture,
    check: Check = _nothing,
    config: ExtractConfig | None = None,
) -> list[str]:
    """The text read from the picture inside ``box`` on page ``number`` (counting from 1),
    one string a line, in reading order. Empty when nothing readable is there."""
    drawn = crop_pixels(pdf_path, number, box)
    if drawn is None:
        return []
    pixels, clipped = drawn
    scale = crop_scale(clipped)
    found = [_to_found(text, scale) for text in reader(_as_array(pixels), check)]
    found = _levelled(found, (clipped[2] - clipped[0]) / 2, (clipped[3] - clipped[1]) / 2)
    look = _Look(_common_sizes(found), {})
    lines = _to_lines(found, number, look, config or ExtractConfig(), whole_page=False)
    ordered = in_reading_order([line for line, ok in lines if ok], [], config or ExtractConfig())
    return [item.text for item in ordered if isinstance(item, Line)]


# --- Pictures ---------------------------------------------------------------------------


def _draw_page(pdf: Any, page: Page) -> tuple[Pixels | None, float]:
    """The page as shown, and its pixels per point. None for an empty page."""
    scale = min(PAGE_SIDE_PX / max(page.width, page.height), MAX_SCALE)
    with PDFIUM_LOCK:
        pdf_page = pdf[page.number - 1]
        try:
            bitmap = pdf_page.render(scale=scale)
            try:
                pixels = _bitmap_pixels(bitmap)
            finally:
                bitmap.close()
        finally:
            pdf_page.close()
    if pixels is None or pixels.data.count(pixels.data[:1]) == len(pixels.data):
        return None, scale  # one shade all over: a blank page
    return _as_array(pixels), scale


def _as_array(pixels: _Pixels) -> Pixels:
    """Three channels (B, G, R), as the OCR models take them."""
    import numpy as np

    array = np.frombuffer(pixels.data, np.uint8).reshape(
        pixels.height, pixels.width, pixels.channels
    )
    return np.repeat(array, 3, axis=2) if pixels.channels == 1 else array[:, :, :3]


# --- From what was read to lines --------------------------------------------------------


def _to_found(text: OcrText, scale: float) -> _Found:
    size = text.size / scale
    half = max(text.width / scale / 2 - MARGIN_EM * size, 0.1)
    x = text.centre[0] / scale
    return _Found(
        text=" ".join(unicodedata.normalize("NFC", text.text).split()),
        score=text.score,
        x0=x - half,
        x1=x + half,
        middle=text.centre[1] / scale,
        size=size,
        stroke=text.stroke,
        tilt=text.tilt,
        readable=text.height < UPRIGHT_RATIO * text.width,
    )


@dataclass(frozen=True)
class _Look:
    """What the PDF's text usually looks like."""

    sizes: list[tuple[float, float, float]]  # (from, to, size), the most used first
    strokes: dict[bool, float]  # the usual thickness, for Chinese (True) and other text

    def size(self, found: _Found) -> float:
        for low, high, size in self.sizes:
            if low <= found.size <= high:
                return size
        return round(found.size * 2) / 2

    def bold(self, found: _Found) -> bool:
        cjk = has_cjk(found.text)
        ratio = CJK_BOLD_RATIO if cjk else BOLD_RATIO
        if found.x1 - found.x0 > BOLD_EM * found.size or found.text.endswith(NOT_TITLE_ENDS):
            return False
        return cjk in self.strokes and found.stroke >= ratio * self.strokes[cjk]

    def tiny(self, found: _Found) -> bool:
        return bool(self.sizes) and found.size < TINY_SHARE * self.sizes[0][2]


def _usual_strokes(found: Iterable[_Found]) -> dict[bool, float]:
    strokes: dict[bool, list[float]] = {True: [], False: []}
    for f in found:
        if f.stroke > 0 and f.readable:
            strokes[has_cjk(f.text)] += [f.stroke] * len(f.text)
    return {cjk: statistics.median(values) for cjk, values in strokes.items() if values}


def _levelled(found: list[_Found], x: float, y: float) -> list[_Found]:
    """The lines of a page scanned askew as if it had been turned level round (x, y)."""
    # Each long line counts by its area: a title says more than small text in a photo.
    long = sorted((f.tilt, (f.x1 - f.x0) * f.size) for f in found if f.x1 - f.x0 > LONG_EM * f.size)
    total = sum(area for _, area in long)
    passed = list(itertools.accumulate(area for _, area in long))
    tilt = next((t for (t, _), p in zip(long, passed, strict=True) if p >= total / 2), 0.0)
    alike = sum(area for t, area in long if abs(t - tilt) <= SAME_TILT)
    if abs(tilt) < MIN_TILT or alike < ASKEW_SHARE * total:
        return found  # level, or only a photo on it leans
    cos, sin = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    result = []
    for f in found:
        dx, dy, half = (f.x0 + f.x1) / 2 - x, f.middle - y, (f.x1 - f.x0) / 2
        centre = x + dx * cos + dy * sin
        middle = y - dx * sin + dy * cos
        result.append(
            replace(f, x0=centre - half, x1=centre + half, middle=middle, tilt=f.tilt - tilt)
        )
    return result


def _in_photos(found: Sequence[_Found]) -> list[_Found]:
    """The text printed on things in the page's photos: it leans, and the page (levelled)
    does not. With the short pieces beside it."""
    long = [f for f in found if abs(f.tilt) > LEANING and len(f.text) >= SHORT_TEXT]

    def beside(short: _Found, text: _Found) -> bool:
        near = text.size * (BESIDE_EM if abs(short.tilt) > LEANING else LEVEL_BESIDE_EM)
        return (
            text.x0 - near <= (short.x0 + short.x1) / 2 <= text.x1 + near
            and abs(short.middle - text.middle) <= near
        )

    scraps = [f for f in found if len(f.text) < SHORT_TEXT and any(beside(f, t) for t in long)]
    return long + scraps


def _blank_strips(picture: Pixels, scale: float) -> tuple[float, float]:
    """The height of the blank strips at the top and bottom of a page, in points."""
    import numpy as np

    grey = picture[:, :, 1]
    marked = np.flatnonzero(np.ptp(grey, axis=1) > BLANK_CONTRAST)
    if len(marked) == 0:
        return 0.0, 0.0
    return float(marked[0]) / scale, float(len(grey) - 1 - marked[-1]) / scale


def _shared_inset(insets: Sequence[tuple[float, float]], height: float) -> tuple[float, float]:
    if not insets:
        return 0.0, 0.0
    above, below = (min(strips) for strips in zip(*insets, strict=True))
    least = MIN_INSET_SHARE * height
    return (above if above >= least else 0.0, below if below >= least else 0.0)


def _common_sizes(found: Iterable[_Found]) -> list[tuple[float, float, float]]:
    """The font sizes used, as ``(from, to, size)``: the band of sizes holding the most
    letters is one size (its middle one), then the same for what is left."""
    left = sorted((f.size, len(f.text)) for f in found if f.readable)
    bands: list[tuple[float, float, float]] = []
    while left:
        best, best_weight = (0, 1), 0
        end = weight = 0
        for start in range(len(left)):
            while end < len(left) and left[end][0] <= left[start][0] * SAME_SIZE_RATIO:
                weight += left[end][1]
                end += 1
            if weight > best_weight:
                best, best_weight = (start, end), weight
            weight -= left[start][1]
        middle = _middle_size(left[best[0] : best[1]])
        # A line measured a little off is still this size.
        low, high = middle / NEAR_SIZE_RATIO, middle * NEAR_SIZE_RATIO
        low, high = min(low, left[best[0]][0]), max(high, left[best[1] - 1][0])
        bands.append((low, high, round(middle * 2) / 2))
        left = [entry for entry in left if not low <= entry[0] <= high]
    return bands


def _middle_size(band: Sequence[tuple[float, int]]) -> float:
    """The size half the letters are smaller than, from (size, letters) pairs."""
    return statistics.median(size for size, letters in band for _ in range(letters or 1))


def _to_lines(
    found: Sequence[_Found],
    number: int,
    look: _Look,
    config: ExtractConfig,
    *,
    whole_page: bool = True,
) -> list[tuple[Line, bool]]:
    """The page's lines, labels joined to their text, each with whether it is sure. With
    ``whole_page``, text far smaller than the rest is not."""
    result = []
    for f in _join_labels(found, config):
        size = look.size(f)
        line = Line(
            page=number,
            text=_tidy(f.text),
            box=(f.x0, f.middle - HALF_LINE_EM * size, f.x1, f.middle + HALF_LINE_EM * size),
            size=size,
            font=OCR_FONT,
            bold=look.bold(f),
            colour="#000000",
            opacity=1.0,
            angle=0,
            z=1,
        )
        sure = f.readable and f.score >= MIN_SCORE and not (whole_page and look.tiny(f))
        result.append((line, sure))
    return result


def _tidy(text: str) -> str:
    """A bullet read as a middle dot is a bullet."""
    if len(text) > 1 and text[0] in "·・∙⋅●":
        return "• " + text[1:].lstrip()
    return text


def _join_labels(found: Sequence[_Found], config: ExtractConfig) -> list[_Found]:
    """Join each bullet or number ("•", "1.", "a)") to the text just right of it."""
    result = list(found)
    for label in [f for f in found if _LABEL.match(f.text)]:
        after = [
            f
            for f in result
            if f is not label
            and abs(f.middle - label.middle) <= SAME_LINE_SHARE * min(f.size, label.size)
            and 0 <= f.x0 - label.x1 + MARGIN_EM * f.size <= config.label_gap_em * f.size
        ]
        if not after:
            continue
        text = min(after, key=lambda f: f.x0)
        joined = replace(text, text=f"{label.text} {text.text}", x0=min(label.x0, text.x0))
        result = [joined if f is text else f for f in result if f is not label]
    return result


def _settle_repeats(
    lines: dict[int, list[Line]], pages: Sequence[Page], config: CleanConfig
) -> dict[int, list[Line]]:
    """Give a margin line that is nearly the text more pages have in that place that text.
    Lines whose digits differ are left alone: page numbers must stay as read."""
    by_number = {page.number: page for page in pages}

    def in_margin(line: Line) -> bool:
        return margin_band(line, by_number[line.page], config) is not None

    counts = Counter(
        line.text for page_lines in lines.values() for line in page_lines if in_margin(line)
    )
    common = [text for text, count in counts.most_common() if count >= config.min_repeat_pages]
    places: dict[str, list[float]] = defaultdict(list)
    for page_lines in lines.values():
        for line in page_lines:
            if in_margin(line) and line.text in common:
                places[line.text].append(line.box[1])

    def settled(line: Line) -> Line:
        if not in_margin(line):
            return line
        for text in common:  # the most common first
            if counts[text] <= counts[line.text]:
                break
            if (
                [c for c in text if c.isdigit()] == [c for c in line.text if c.isdigit()]
                and abs(statistics.median(places[text]) - line.box[1]) <= config.position_slack_pt
                and difflib.SequenceMatcher(None, text, line.text).ratio() >= SAME_TEXT
            ):
                return replace(line, text=text)
        return line

    return {number: [settled(line) for line in found] for number, found in lines.items()}


def _read_page(
    page: Page,
    lines: list[Line],
    unsure: list[Line],
    in_photo: list[Line],
    all_scans: bool,
    config: ExtractConfig,
) -> tuple[Page, list[Removed]]:
    """The page with its lines, and what is left out of it."""
    area = page.width * page.height
    covered = sum(_area(image.box) for image in page.images)  # a scan can come in strips
    small = [] if covered >= config.full_page_share * area else list(page.images)
    # Text inside a small picture belongs to that picture, which stays.
    lines = [line for line in lines if not _on_any(line, small)]
    unsure = [line for line in unsure if not _on_any(line, small)]
    in_photo = [line for line in in_photo if not _on_any(line, small)]
    left_out = [Removed(line, "uncertain_text") for line in unsure + in_photo]
    letters = sum(1 for line in lines for c in line.text if c.isalnum())
    if letters == 0:  # a mark or two in a picture, not text
        return page, left_out + [Removed(line, "uncertain_text") for line in lines]
    images = list(page.images)
    if not small and all_scans and letters >= LITTLE_TEXT and len(unsure) < MANY_TINY:
        left_out += [Removed(image, "scanned_page") for image in images]
        images = []
    top = max((image.z for image in images), default=0) + 1
    lines = [replace(line, z=top) for line in lines]
    if small:
        items = in_reading_order(lines, images, config)
    else:  # the whole page's picture goes under its title, not above it in the last section
        ordered = in_reading_order(lines, [], config)
        at = _after_title(ordered, page.height)
        items = (*ordered[:at], *images, *ordered[at:])
    return replace(page, items=items, scanned=False, read=True), left_out


def _after_title(items: Sequence[Line | Image], height: float) -> int:
    """Where the page's title ends in ``items``: its largest text in the top half, which can
    be several lines."""
    top = [i.size if isinstance(i, Line) and i.box[1] < height / 2 else 0.0 for i in items]
    largest = max(top)
    if largest == 0:
        return 0
    at = top.index(largest) + 1
    while at < len(top) and top[at] == largest:
        at += 1
    return at


def _area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _on_any(line: Line, images: Sequence[Image]) -> bool:
    x, y = (line.box[0] + line.box[2]) / 2, (line.box[1] + line.box[3]) / 2
    return any(i.box[0] <= x <= i.box[2] and i.box[1] <= y <= i.box[3] for i in images)
