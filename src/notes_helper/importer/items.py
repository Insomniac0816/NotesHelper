"""What the PDF extractor produces: lines, images and removed items, page by page.

Coordinates are PDF points on the page **as the viewer shows it** (after ``/Rotate``), with
the origin at the top-left corner and y growing downwards. A box is ``(x0, top, x1, bottom)``.
Must not import Qt.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

Box = tuple[float, float, float, float]

# Found by the extractor (extract.py):
# hidden_text: invisible, or under an image drawn on top of it (unless that image is a
#   picture of the same text: then the text is its caption, task 7.3).
# hidden_image: under another image drawn on top of it.
# decorative_image: an icon, bullet, rule or solid fill, a text's shadow, a piece of a display
#   equation's picture, or drawn off the page.
#   The tree builder (build.py) adds badges behind a label and plain card panels behind text.
# Found by the cleaner (clean.py), from what repeats across pages:
# watermark: repeated text that is see-through, rotated, or a credit line ("slide by ...").
# header, footer: other repeated text in the top or bottom margin band.
# page_number: a number in the margin that follows the page index.
# repeated_image: the same picture in the same place on many pages (a logo).
# table_of_contents: a contents, outline or agenda page; one item stands for the whole table.
# Found when reading a page that is only a picture (scan.py, task 8.4):
# scanned_page: the picture of a page whose text was read from it.
# uncertain_text: text the OCR is not sure of, or that is turned or vertical.
# Found when reading a PowerPoint or Word file (office/, task 8.5), besides those above:
# speaker_notes: the notes under a slide; one item for the whole slide.
# unsupported: a kind of chart, or a picture in a format, that the app cannot draw (stacked bars,
#   EMF, WMF, TIFF), as a line that names it.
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
    "scanned_page",
    "uncertain_text",
    "speaker_notes",
    "unsupported",
]

SCANNED_MESSAGE: Final = (
    "No text was found in this PDF, not even in its pictures, so there is nothing to import."
)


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
    # A picture drawn just before a text object and round it, reaching at most this many
    # times the text's font size past it on each side, is that text's shadow: decorative,
    # and it hides nothing (a PowerPoint text shadow or glow, saved as a picture).
    shadow_margin_em: float = 1.5
    # Display equations (``maths``) are taken as a picture of the page at this many pixels
    # per point, with this margin (points) round them, never reaching past half the way
    # to the text beside them. Set ``display_equations`` False to keep them as text.
    display_equations: bool = True
    equation_scale: float = 3.0
    equation_margin_pt: float = 3.0
    # A picture drawn over text is a picture of that text (an equation picture over its own
    # equation) when no visible text is on it, the text under it spans at least this share
    # of its width, and it is at most this many lines of that text tall. The text becomes
    # its caption instead of being flagged as hidden.
    own_text_min_width_share: float = 0.5
    own_text_max_lines: float = 4.0
    # Set False to keep the text of tables drawn with lines as lines.
    tables: bool = True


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
class BuildConfig:
    """Thresholds for turning cleaned lines into the node tree (``build.py``). Sizes ending
    in ``_em`` are multiples of the font size."""

    # A wrapped line joins the line above it when the gap between them is at most this.
    join_gap_em: float = 0.6
    # Lines whose sizes differ by at most this (points) can belong to one paragraph.
    join_size_slack_pt: float = 0.5
    # A title has at most this many words and does not end like a sentence.
    title_max_words: int = 12
    # One size outranks another when it is larger by more than this many points and by more
    # than this share of the smaller size. Auto-fit shifts sizes by a point or two per slide.
    size_step_pt: float = 1.0
    size_step_share: float = 0.05
    # Titles in one font, weight and colour are one style (one level) when their sizes differ
    # by at most this share, so a slide shrunk by auto-fit keeps its levels.
    same_style_size_share: float = 0.2
    # Small all-caps labels ("REAL EXAMPLE", "WHY IT MATTERS") are one style, whatever their
    # colour, when their sizes differ by at most this (points).
    label_size_slack_pt: float = 1.5
    # An all-caps label of at most this many words, right above a title at least this many
    # times its size and at most ``kicker_gap_em`` (of the title's size) above it, is a kicker:
    # it names the section the title belongs to, so it becomes the title's parent.
    kicker_max_words: int = 6
    kicker_size_ratio: float = 1.2
    kicker_gap_em: float = 2.5
    # A bullet or numbered line indented by at least ``indent_min_em`` (of its size) and at
    # most ``indent_max_em`` from the line before is a sub-point of it.
    indent_min_em: float = 1.0
    indent_max_em: float = 6.0
    # A chapter title on the first page, compared case ignored ("Chapter 4", "Lecture 2").
    chapter_patterns: tuple[str, ...] = (
        r"^(?:chapter|chap\.?|lecture|lec\.?|week|topic|unit|module|part|session)\s*\d+",
    )
    # A slide title (or the kicker above it, or a title first on its page after merged
    # repeats) repeated from an earlier page, while that title
    # is still open, is merged into it: one node, with the children of both. Titles are
    # compared case ignored, on their words only, after dropping a trailing marker matching
    # one of these: "(cont.)", "cont'd", "- continued", "(2)", "(1/2)", "(2 of 3)", "(Part 2)".
    merge_repeated_titles: bool = True
    continued_patterns: tuple[str, ...] = (
        r"[(\[]?\s*(?<!\w)cont(?:inued|inue|['\u2019]?d)?\b\.?\s*(?:\.\.\.|\u2026)?\s*[)\]]?",
        r"[(\[]\s*(?:part\s+)?\d{1,2}(?:\s*(?:/|of)\s*\d{1,2})?\s*[)\]]",
    )
    # Slack, in points, when testing whether a line lies on top of an image.
    cover_slack_pt: float = 1.0
    # A picture behind exactly one label is a badge (flagged, not imported) when it covers at
    # most this share of the page, is at most this many times the label's height, has the
    # label's centre within this share of its width and height from its own centre, and no
    # other picture covers ``badge_part_share`` of it (it is not part of a diagram).
    badge_max_page_share: float = 0.03
    badge_max_height_lines: float = 4.0
    badge_centre_share: float = 0.2
    badge_part_share: float = 0.6
    # A picture behind two or more lines in two or more styles (a card: a title and its text)
    # is a panel (flagged, not imported) when at least this share of its inside is one colour
    # (``Image.plain_share``) and it is not part of a bigger picture. A diagram's lines and
    # boxes keep it below this.
    panel_min_plain_share: float = 0.995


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
    # Stretches of ``text`` set in a maths font, ``(start, end)``: Formula marks (task 7.23).
    maths: tuple[tuple[int, int], ...] = ()
    # The style of its first and last words, maths left out: font, bold and colour. None if it
    # has none, or was not measured. A line's own style is that of most of its text.
    head: tuple[str, bool, str] | None = None
    tail: tuple[str, bool, str] | None = None
    # A table drawn with lines (``grids``): its cells, as a table node's content
    # (``core.table``). ``text`` is then the words of its cells and ``box`` the whole table.
    table: str = ""


@dataclass(frozen=True)
class Image:
    """A picture drawn on a page."""

    page: int
    box: Box
    z: int
    pixel_size: tuple[int, int]
    digest: str  # SHA-1 of the image's raw (still encoded) data, to spot repeats
    path: Path | None  # the saved PNG, or None if not saved or it could not be decoded
    # Share of the inside of the picture (without its outer edge) that is exactly one colour:
    # 1.0 for a flat fill such as a blank panel. Measured only for pictures with text drawn
    # on top of them; 0.0 otherwise, or if it could not be decoded.
    plain_share: float = 0.0
    # The text the picture shows, which becomes the image node's caption: a display
    # equation's text, or the text an equation picture is drawn over. Empty otherwise.
    caption: str = ""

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


# The order of the groups of left-out items (task 9.13): the most likely to hold something
# worth restoring first.
REASON_ORDER: Final[tuple[RemovedReason, ...]] = (
    "hidden_text",
    "hidden_image",
    "uncertain_text",
    "unsupported",
    "speaker_notes",
    "table_of_contents",
    "watermark",
    "header",
    "footer",
    "repeated_image",
    "decorative_image",
    "scanned_page",
    "page_number",
)


def by_reason(removed: Iterable[Removed]) -> dict[RemovedReason, tuple[Removed, ...]]:
    """``removed`` in groups, in ``REASON_ORDER``; each keeps its order. No empty groups."""
    found: dict[RemovedReason, list[Removed]] = {}
    for r in removed:
        found.setdefault(r.reason, []).append(r)
    return {reason: tuple(found[reason]) for reason in REASON_ORDER if reason in found}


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
    read: bool = False  # True when its text was read from its picture (scan.py)
    # Blank strips at the top and bottom that every page read from its picture has (a slide
    # printed on a taller page): the margin bands of the cleaner start after them.
    inset: tuple[float, float] = (0.0, 0.0)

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
