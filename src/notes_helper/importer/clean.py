"""Remove watermarks, headers, footers, page numbers, repeated images and tables of
contents from extracted pages. Must not import Qt.

Built on what the extraction spike found (``docs/spike-extraction.md``, problems for 2.2):

- Repeats are found across pages after digits are replaced by a placeholder, so "Page 3 of
  12" and "Page 4 of 12" are the same text.
- Repetition alone is never enough, and neither is position alone. Repeated text is a
  header or footer only in the same place inside the top or bottom margin band, and a
  watermark only if it is see-through, rotated, or a credit line. So a slide title repeated
  over a few slides, or one at the top of most slides in a short deck but lower down on
  others, stays.
- A credit line found that way is a watermark on every page that has it, in the same print,
  wherever it sits: lecturers move it aside, or onto a picture that fills the slide.
- A page number is a bare number in the margin, in the same place on many pages, whose
  value follows the page index. Numbered section badges ("01" to "10") do not.
- A table of contents has a title such as "Contents", "Coverage" or "What We'll Cover",
  and entries that end in page numbers or repeat text from later pages. It is removed as
  one item per page.

Nothing is dropped silently: every removed item is returned with a reason, so the student
can restore it. All thresholds are in ``CleanConfig``.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Final, Protocol

from notes_helper.importer.items import (
    Box,
    CleanConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
    RemovedReason,
)

_DIGITS: Final = re.compile(r"\d+")
# A page number on its own: "7", "- 7 -", "Page 7", "p. 7", "Slide 7", "7 of 20", "7 / 20".
_PAGE_NUMBER: Final = re.compile(
    r"^[-\u2013\u2014(\[]?\s*(?:(?:page|p\.|pg\.?|slide)\s*)?(\d{1,4})(?:\s*(?:of|/)\s*\d{1,4})?"
    r"\s*[-\u2013\u2014)\]]?$",
    re.IGNORECASE,
)
# Numbering or a bullet at the start of a line: "1.", "2.1", "01 ·", "a)", "(iv)", "•".
_LEADING_LABEL: Final = re.compile(
    r"^(?:[^\w\s]+|\d+(?:\.\d+)*[.)]?|[a-z][.)]|\(?[ivx]{1,4}\))(?:\s+|$)", re.IGNORECASE
)
# A table-of-contents entry that ends in its page number, often after dot leaders.
_ENDS_IN_PAGE: Final = re.compile(r"[^\W\d_].*?(?:\.{2,}|…|\s)\s*\d{1,4}$")
_NUMBER_ONLY: Final = re.compile(r"^\W*\d{1,3}\W*$")
_NON_WORD: Final = re.compile(r"[\W_]+")
_SIZE_SLACK_PT: Final = 0.5  # sizes are rounded to half a point


def clean(result: ExtractResult, config: CleanConfig | None = None) -> ExtractResult:
    """Return ``result`` without its watermarks, headers, footers, page numbers, repeated
    images and tables of contents.

    Every item taken off a page is added to ``removed`` with its reason, after what the
    extractor already removed on the same page. Pages keep their other items in reading
    order, and their ``scanned`` flag.
    """
    config = config or CleanConfig()
    pages = result.pages
    taken: set[int] = set()  # id() of every removed item: equal items can sit on one page
    found: list[Removed] = []

    def take(item: Item, reason: RemovedReason, parts: tuple[Item, ...] = ()) -> None:
        found.append(Removed(item, reason, parts))
        taken.update(id(i) for i in (item, *parts))

    _find_page_numbers(pages, config, taken, take)
    _find_repeated_text(pages, config, taken, take)
    _find_repeated_images(pages, config, taken, take)
    kept = tuple(_without(page, taken) for page in pages)
    _find_tables_of_contents(kept, config, take)
    kept = tuple(_without(page, taken) for page in kept)

    order = {id(item): (page.number, i) for page in pages for i, item in enumerate(page.items)}
    found.sort(key=lambda r: order[id(r.item)])
    # Stable sort: on each page, the extractor's removals stay first.
    removed = sorted([*result.removed, *found], key=lambda r: r.page)
    return ExtractResult(pages=kept, removed=tuple(removed))


class Take(Protocol):
    def __call__(
        self, item: Item, reason: RemovedReason, parts: tuple[Item, ...] = ...
    ) -> None: ...


def _without(page: Page, taken: set[int]) -> Page:
    return replace(page, items=tuple(i for i in page.items if id(i) not in taken))


# --- Repeats ---------------------------------------------------------------------------


def _key(text: str) -> str:
    """The text as compared across pages: case and spacing ignored, digits as ``#``."""
    return _DIGITS.sub("#", " ".join(text.casefold().split()))


def _loose_key(text: str) -> str:
    """``_key`` without any spaces, so a number split in two ("202 6") is still one number."""
    return _DIGITS.sub("#", "".join(text.casefold().split()))


def _repeats(lines: list[Line]) -> list[list[Line]]:
    """Split lines with the same key into true repeats: lines whose text is the same, or
    differs only in a number that follows the page index ("Notes - 5" on page 5). Other
    numbers must match exactly, so badges "01" and "02" are not one repeat."""
    exact = {" ".join(line.text.casefold().split()) for line in lines}
    if len(exact) == 1:
        return [lines]
    offsets: set[int] | None = None
    for line in lines:
        own = {int(d) - line.page for d in _DIGITS.findall(line.text)}
        offsets = own if offsets is None else offsets & own
    if offsets:
        return [lines]
    by_text: dict[str, list[Line]] = defaultdict(list)
    for line in lines:
        by_text[" ".join(line.text.casefold().split())].append(line)
    return list(by_text.values())


def _repeat_threshold(pages: Sequence[Page], config: CleanConfig) -> int:
    return max(config.min_repeat_pages, math.ceil(config.repeat_page_share * len(pages)))


def _near(a: Box, b: Box, slack: float) -> bool:
    """True if two boxes are in the same place: the same height on the page, and the same
    left edge, right edge or centre (so right-aligned "9" and "10" match)."""
    if abs(_middle(a) - _middle(b)) > slack:
        return False
    return (
        abs(a[0] - b[0]) <= slack
        or abs(a[2] - b[2]) <= slack
        or abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2) <= slack
    )


def _same_place[T: Item](items: Iterable[T], slack: float) -> list[list[T]]:
    """Group items by place on the page; each group is compared with its first item."""
    groups: list[list[T]] = []
    for item in items:
        for group in groups:
            if _near(group[0].box, item.box, slack):
                group.append(item)
                break
        else:
            groups.append([item])
    return groups


def _span(boxes: Iterable[Box]) -> Box:
    bs = list(boxes)
    return (
        min(b[0] for b in bs),
        min(b[1] for b in bs),
        max(b[2] for b in bs),
        max(b[3] for b in bs),
    )


def _middle(box: Box) -> float:
    return (box[1] + box[3]) / 2


def _page_count(items: Iterable[Item]) -> int:
    return len({item.page for item in items})


def margin_band(line: Line, page: Page, config: CleanConfig) -> str | None:
    """ "top" or "bottom" if the line lies wholly inside that margin band, else None."""
    above, below = page.inset
    band = config.margin_band_share * (page.height - above - below)
    if line.box[3] <= above + band:
        return "top"
    if line.box[1] >= page.height - below - band:
        return "bottom"
    return None


def _lines(pages: Sequence[Page], taken: set[int]) -> Iterable[tuple[Page, Line]]:
    for page in pages:
        for line in page.lines:
            if id(line) not in taken:
                yield page, line


def _find_page_numbers(
    pages: Sequence[Page], config: CleanConfig, taken: set[int], take: Take
) -> None:
    """Bare numbers in the margin, in one place on many pages, that follow the page index."""
    runs: dict[tuple[str, str], list[tuple[Line, int]]] = defaultdict(list)
    for page, line in _lines(pages, taken):
        match = _PAGE_NUMBER.match(line.text.strip())
        band = margin_band(line, page, config)
        if match and band:
            runs[(_key(line.text), band)].append((line, int(match[1])))
    for run in runs.values():
        values = {id(line): value for line, value in run}
        found: set[int] = set()  # offsets (number minus page) of the page-number runs
        for group in _same_place((line for line, _ in run), config.position_slack_pt):
            offsets = Counter(values[id(line)] - line.page for line in group)
            offset, count = offsets.most_common(1)[0]
            if count >= config.min_repeat_pages and count >= config.page_number_share * len(group):
                found.add(offset)
        # Once the run is known, a page number that has moved on its page (a wide "96"
        # pushed down and out) still counts: same band, same style of text, right value.
        for line, value in run:
            if value - line.page in found:
                take(line, "page_number")


def _is_faint(line: Line, config: CleanConfig) -> bool:
    turn = line.angle % 360
    return (
        line.opacity <= config.watermark_max_opacity
        or min(turn, 360 - turn) >= config.watermark_min_angle
    )


def _find_repeated_text(
    pages: Sequence[Page], config: CleanConfig, taken: set[int], take: Take
) -> None:
    """Watermarks (see-through, rotated or credit lines), headers and footers."""
    threshold = _repeat_threshold(pages, config)
    credits = [re.compile(p, re.IGNORECASE) for p in config.credit_patterns]

    # See-through or rotated text repeated on many pages, wherever it is drawn.
    faint: dict[str, list[Line]] = defaultdict(list)
    for _, line in _lines(pages, taken):
        if _is_faint(line, config):
            faint[_key(line.text)].append(line)
    for lines in faint.values():
        for repeat in _repeats(lines):
            if _page_count(repeat) >= threshold:
                for line in repeat:
                    take(line, "watermark")

    # Other text repeated in one place inside the top or bottom margin band.
    margin: dict[tuple[str, str], list[Line]] = defaultdict(list)
    for page, line in _lines(pages, taken):
        band = margin_band(line, page, config)
        if band:
            margin[(_key(line.text), band)].append(line)
    found: list[tuple[str, str, Box, RemovedReason]] = []  # key, band, span, reason
    credit_lines: dict[tuple[str, str], float] = {}  # text and font: size
    for (key, band), lines in margin.items():
        for group in _same_place(lines, config.position_slack_pt):
            for repeat in _repeats(group):
                if _page_count(repeat) < threshold:
                    continue
                reason: RemovedReason = "header" if band == "top" else "footer"
                if any(p.search(repeat[0].text) for p in credits):
                    reason = "watermark"
                    credit_lines[(_loose_key(repeat[0].text), repeat[0].font)] = repeat[0].size
                for line in repeat:
                    take(line, reason)
                found.append((key, band, _span(line.box for line in repeat), reason))

    # The same credit line, in the same print, on the pages where it was moved.
    for _, line in list(_lines(pages, taken)):
        size = credit_lines.get((_loose_key(line.text), line.font))
        if size is not None and abs(line.size - size) <= _SIZE_SLACK_PT:
            take(line, "watermark")

    # What is left of a repeat where a picture covers part of it ("Faculty N ... es"): a
    # piece of its text, inside its span, at its height.
    slack = config.position_slack_pt
    for page, line in list(_lines(pages, taken)):
        band = margin_band(line, page, config)
        key = _key(line.text)
        for found_key, found_band, span, reason in found:
            if (
                band == found_band
                and key in found_key
                and abs(_middle(line.box) - _middle(span)) <= slack
                and line.box[0] >= span[0] - slack
                and line.box[2] <= span[2] + slack
            ):
                take(line, reason)
                break


def _find_repeated_images(
    pages: Sequence[Page], config: CleanConfig, taken: set[int], take: Take
) -> None:
    """The same picture (same data) in the same place on many pages, such as a logo."""
    threshold = _repeat_threshold(pages, config)
    by_digest: dict[str, list[Image]] = defaultdict(list)
    for page in pages:
        for image in page.images:
            if id(image) not in taken:
                by_digest[image.digest].append(image)
    for images in by_digest.values():
        for group in _same_place(images, config.position_slack_pt):
            if _page_count(group) >= threshold:
                for image in group:
                    take(image, "repeated_image")


# --- Tables of contents ----------------------------------------------------------------


def _words(text: str) -> str:
    """Lower-case words without leading numbering or bullets, for matching entries."""
    text = text.casefold().strip()
    while match := _LEADING_LABEL.match(text):
        if not match.group():
            break
        text = text[match.end() :]
    return " ".join(_NON_WORD.sub(" ", text).split())


def _is_toc_title(line: Line, below: Sequence[Line], page: Page, config: CleanConfig) -> bool:
    """True for a short title such as "Contents" near the top of the page, set at least as
    large as all the text after it (so a small label holding "topics" is not a title)."""
    if line.box[1] > config.toc_title_zone_share * page.height:
        return False
    if any(other.size > line.size + _SIZE_SLACK_PT for other in below):
        return False
    words = _words(line.text)
    if not words or len(words.split()) > config.toc_title_max_words:
        return False
    padded = f" {words} "
    return any(f" {title} " in padded for title in config.toc_titles)


def _is_toc(entries: Sequence[Line], later: str, config: CleanConfig) -> bool:
    """True if enough of the lines are entries: they end in a page number, or repeat text
    from later pages. Lines that are only a number (entry numbers) do not count."""
    hits = misses = 0
    for line in entries:
        if _NUMBER_ONLY.match(line.text):
            continue
        words = _words(line.text)
        if _ENDS_IN_PAGE.search(line.text.strip()) or (
            len(words.replace(" ", "")) >= config.toc_min_entry_chars and f" {words} " in later
        ):
            hits += 1
        else:
            misses += 1
    return hits >= config.toc_min_entries and hits >= config.toc_entry_share * (hits + misses)


def _find_tables_of_contents(pages: Sequence[Page], config: CleanConfig, take: Take) -> None:
    """A contents, outline or agenda page: a title, then entries. The title and everything
    after it on the page (in reading order) are removed as one item. A page of only entries
    right after it, in the same print, is more of the table and goes too, as an item of its own."""
    texts = [" ".join(_words(line.text) for line in page.lines) for page in pages]
    for index, page in enumerate(pages):
        lines = page.lines
        for i, line in enumerate(lines):
            if _is_toc_title(line, lines[i + 1 :], page, config):
                later = f" {' '.join(texts[index + 1 :])} "
                if _is_toc(lines[i + 1 :], later, config):
                    start = page.items.index(line)
                    take(line, "table_of_contents", page.items[start + 1 :])
                    _take_more_contents(
                        pages[index + 1 :], texts[index + 1 :], lines[i + 1 :], take, config
                    )
                break


def _take_more_contents(
    pages: Sequence[Page],
    texts: Sequence[str],
    entries: Sequence[Line],
    take: Take,
    config: CleanConfig,
) -> None:
    """Remove the pages at the start of ``pages`` that go on with a table of contents whose
    lines are ``entries``. ``texts`` are the words of each page."""
    sizes = Counter(line.size for line in entries)
    size = sizes.most_common(1)[0][0] if sizes else 0.0
    for index, page in enumerate(pages):
        lines = page.lines
        later = f" {' '.join(texts[index + 1 :])} "
        # The same small print all down the page: a page of text that starts right after the
        # table, or a list of points that later pages repeat, is not in it.
        if any(abs(line.size - size) > _SIZE_SLACK_PT for line in lines) or not _is_toc(
            lines, later, config
        ):
            return
        take(page.items[0], "table_of_contents", page.items[1:])
