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

# hidden_text: invisible, or under an image drawn on top of it.
# hidden_image: under another image drawn on top of it.
# decorative_image: an icon, bullet, rule or solid fill, or drawn off the page.
RemovedReason = Literal["hidden_text", "hidden_image", "decorative_image"]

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

    @property
    def page(self) -> int:
        return self.item.page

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
