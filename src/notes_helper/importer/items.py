"""What the PDF extractor produces: lines, images and removed items, page by page.

Coordinates are PDF points on the page **as the viewer shows it** (after ``/Rotate``), with
the origin at the top-left corner and y growing downwards. A box is ``(x0, top, x1, bottom)``.
Must not import Qt.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

Box = tuple[float, float, float, float]

# Found by the extractor (extract.py):
# hidden_text: invisible, or under an image drawn on top of it.
# hidden_image: under another image drawn on top of it.
# decorative_image: an icon, bullet, rule or solid fill, or drawn off the page.
# Found by the cleaner (clean.py), from what repeats across pages:
# watermark: repeated text that is see-through, rotated, or a credit line ("slide by ...").
# header, footer: other repeated text in the top or bottom margin band.
# page_number: a number in the margin that follows the page index.
# repeated_image: the same picture in the same place on many pages (a logo).
# table_of_contents: a contents, outline or agenda page; one item stands for the whole table.
RemovedReason = Literal[
    "hidden_text",
    "hidden_image",
    "decorative_image",
    "watermark",
    "header",
    "footer",
    "page_number",
    "repeated_image",
    "table_of_contents",
]

SCANNED_MESSAGE: Final = "Scanned PDF not supported yet: this PDF has no text you can select."


class ScannedPdfError(Exception):
    """The PDF has no usable text layer: every page is a picture, or has no text at all."""

    def __init__(self, message: str = SCANNED_MESSAGE) -> None:
        super().__init__(message)


@dataclass(frozen=True)
class ExtractConfig:
    """Thresholds for extraction. Sizes ending in ``_em`` are multiples of the font size."""

    # Within one baseline, a horizontal gap wider than this starts a new line. Columns,
    # side-by-side cards and a footer's separate parts then become separate lines.
    split_gap_em: float = 1.5
    # A short label ("•", "1.", "a)") is kept with the text after it up to this gap, so a
    # bullet set off by a tab stays on its line instead of forming a column of its own.
    label_gap_em: float = 4.0
    # Extra gap, beyond the line's usual letter spacing, that counts as a word space.
    word_gap_em: float = 0.2
    # A vertical whitespace channel at least this wide separates columns.
    column_gap_pt: float = 6.0
    # A horizontal gap this many times the page's usual line height is a section break,
    # cut before columns are looked for (a row spanning the page under two columns).
    section_gap_lines: float = 1.5
    # Images whose longer side is shorter than this are icons or bullets (decorative).
    min_image_side_pt: float = 40.0
    # Images this thin are rules or bars (decorative).
    min_image_thickness_pt: float = 4.0
    # Images with this few pixels in either direction are solid fills (decorative).
    min_image_pixels: int = 4
    # An image covering at least this share of the page counts as a full-page picture.
    full_page_share: float = 0.6
    # Top and bottom bands, as a share of the page height, where a footer or credit line
    # may sit beside a full-page picture without the page counting as text.
    margin_band_share: float = 0.1
    # Slack, in points, when testing whether an image covers a character.
    cover_slack_pt: float = 1.0


@dataclass(frozen=True)
class CleanConfig:
    """Thresholds for removing watermarks, headers, footers, page numbers, repeated
    images and tables of contents (``clean.py``)."""

    # Text or an image counts as repeated when it is on at least this share of the pages,
    # and on at least ``min_repeat_pages`` pages. A footer missing on the title slide
    # still passes; a slide title repeated over a few slides does not.
    repeat_page_share: float = 0.5
    min_repeat_pages: int = 3
    # Repeats in the same place may move this far (points) from page to page.
    position_slack_pt: float = 12.0
    # Top and bottom bands, as a share of the page height, where headers, footers and
    # page numbers sit. A line must lie wholly inside a band.
    margin_band_share: float = 0.12
    # Text at most this opaque (0 to 1) is see-through: a watermark when it repeats.
    watermark_max_opacity: float = 0.9
    # Text turned at least this far from upright (degrees) is a watermark when it repeats.
    watermark_min_angle: int = 10
    # Repeated margin text matching one of these (case ignored) is a credit line, which
    # counts as a watermark rather than a footer.
    credit_patterns: tuple[str, ...] = (
        r"©",
        r"\(c\)",
        r"\bcopyright",
        r"\ball rights reserved\b",
        r"\bslides? (?:by|from|courtesy)\b",
        r"\b(?:prepared|created|adapted) by\b",
        r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    )
    # Shares of a run of page numbers that must follow the page index (number minus page
    # stays the same) for the run to count as page numbers.
    page_number_share: float = 0.8
    # Titles of a table of contents, compared after lower-casing, dropping punctuation and
    # numbering. A title matches if it holds one of these as whole words and has at most
    # ``toc_title_max_words`` words.
    toc_titles: tuple[str, ...] = (
        "contents",
        "table of contents",
        "outline",
        "agenda",
        "coverage",
        "topics",
        "what we ll cover",
        "what we will cover",
        "in this lecture",
        "in this chapter",
    )
    toc_title_max_words: int = 6
    # The title must start in this top share of the page.
    toc_title_zone_share: float = 0.4
    # A table needs at least this many entries, and this share of the other lines on the
    # page must be entries: lines ending in a page number, or repeating text from later
    # pages. Lines that are only a number (entry numbers) are not counted either way.
    toc_min_entries: int = 3
    toc_entry_share: float = 0.6
    # Entries shorter than this many letters are not matched against later pages.
    toc_min_entry_chars: int = 3


@dataclass(frozen=True)
class Line:
    """One run of text on one baseline, as the student sees it."""

    page: int  # counting from 1
    text: str
    box: Box
    size: float  # font size as drawn (nominal size times the text matrix scale), to 0.5 pt
    font: str  # base font name without the subset prefix, e.g. "Calibri-Bold"
    bold: bool
    colour: str  # "#rrggbb"
    opacity: float  # 0 (invisible) to 1 (opaque)
    angle: int  # degrees counter-clockwise as shown on screen; 0 is upright
    z: int  # drawing order of its first text object; higher is drawn later (on top)


@dataclass(frozen=True)
class Image:
    """A picture drawn on a page."""

    page: int
    box: Box
    z: int
    pixel_size: tuple[int, int]
    digest: str  # SHA-1 of the image's raw (still encoded) data, to spot repeats
    path: Path | None  # the saved PNG, or None if not saved or it could not be decoded

    @property
    def description(self) -> str:
        w, h = self.box[2] - self.box[0], self.box[3] - self.box[1]
        return f"Image {w:.0f}x{h:.0f} pt on page {self.page}"


Item = Line | Image


@dataclass(frozen=True)
class Removed:
    """Something the import left out. The student can restore it, so keep the item."""

    item: Item
    reason: RemovedReason
    # Other items on the same page removed together with ``item`` and restored with it:
    # the rest of a table of contents, whose ``item`` is its title.
    parts: tuple[Item, ...] = ()

    @property
    def page(self) -> int:
        return self.item.page

    @property
    def items(self) -> tuple[Item, ...]:
        return (self.item, *self.parts)

    @property
    def content(self) -> str:
        return self.item.text if isinstance(self.item, Line) else self.item.description


@dataclass(frozen=True)
class Page:
    number: int  # counting from 1
    width: float  # as shown, after /Rotate
    height: float
    rotation: int  # the page's /Rotate, clockwise degrees
    items: tuple[Item, ...]  # kept lines and images, in reading order
    # True when the page is only a picture: images and no visible text, or a picture
    # covering most of the page with visible text only in the top or bottom margin band
    # beside it (text under the picture is already in ``removed`` as hidden_text).
    scanned: bool

    @property
    def lines(self) -> tuple[Line, ...]:
        return tuple(i for i in self.items if isinstance(i, Line))

    @property
    def images(self) -> tuple[Image, ...]:
        return tuple(i for i in self.items if isinstance(i, Image))


@dataclass(frozen=True)
class ExtractResult:
    pages: tuple[Page, ...]
    removed: tuple[Removed, ...]

    @property
    def lines(self) -> tuple[Line, ...]:
        return tuple(line for page in self.pages for line in page.lines)

    @property
    def items(self) -> tuple[Item, ...]:
        return tuple(item for page in self.pages for item in page.items)
