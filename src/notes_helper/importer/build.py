"""Build the node tree (chapter, heading, block, line, image) from cleaned pages.
Must not import Qt.

Built on what the extraction spike found (``docs/spike-extraction.md``, problems for 2.3):

- Lines that wrap are joined into one paragraph: the same style, close below the line
  before, overlapping it, and not starting with a bullet or a number. Bullet symbols are
  dropped; numbering such as "1.2" or "a)" is kept.
- The chapter is a "Chapter 4" style title on the first page with text, or else the largest
  text there. Text above it on that page (a course code, a kicker) goes under it.
- A title is a short paragraph that stands out from the paragraph after it: larger, or
  bold, coloured or in capitals where that one is not. Everything else is body text.
- A small all-caps label right above a larger title (a kicker, "01 · INTRODUCTION") names
  the section: it becomes the parent of that title, so size order is not followed there.
- Titles nest by size, on one stack for the whole document: pages never decide grouping, so
  a block can run onto the next page. A title in the same style as one still open is its
  sibling, which keeps levels steady when auto-fit shrinks a slide by a point or two.
- Body text goes under the nearest title. A bullet indented under another bullet, or a
  numbered point after a line ending in ":", is its child.
- A small pill or badge picture behind a single label, and a plain card panel behind a
  title and its text, are not content: they are flagged as removed (``decorative_image``)
  so the student can restore them. Other pictures, including diagrams with labels on top,
  become image nodes where they are read, or just before the title they sit above.
- A slide title repeated on a later slide ("Memory", "Memory (cont.)") while it is still
  open is merged into it, and so is a repeated kicker above it or a subtitle repeated at
  the top of the slide (only merged repeats before it on the page). Nothing is closed by the
  repeat, so the next slide's titles nest as they did before it (a third sub-block goes
  beside the second, under the block holding it); lines right after the repeat go under
  the merged title. The merged node keeps the first page as ``source_page``, records the
  last in ``last_page``, and holds the repeat's lines in ``sources``.
- A short numbered line that is bold or larger than the text ("6. Examples", "1.2.4 Moles")
  is a section: its number gives its level, not its size. A line that is only "Chapter 3"
  is joined to the title under it.
- A word broken at a hyphen at the end of a line is made whole if the document has the whole
  word elsewhere; otherwise the hyphen stays, as it may be the word's own ("multi-store").
- Titles directly under the chapter that hold other titles are headings, and so are titles
  there in the same style; other titles are blocks.

Every node keeps its ``source_page``, and the items it was made from. All thresholds are in
``BuildConfig``.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Final, Literal

from notes_helper.core.marks import Format, Mark, Marks, normalise
from notes_helper.core.model import NodeType
from notes_helper.importer.cjk import is_cjk
from notes_helper.importer.items import (
    Box,
    BuildConfig,
    ExtractResult,
    Image,
    Item,
    Line,
    Page,
    Removed,
)

# A bullet at the start of a line: symbols, arrows, shapes, dingbats, symbol-font glyphs
# (private use area), or a dash followed by a space.
_BULLET: Final = re.compile(
    r"^(?:[\u2022\u2023\u2043\u2219\u00b7*\u2190-\u21ff\u25a0-\u25ff\u2600-\u27bf"
    r"\ue000-\uf8ff]|[-\u2013\u2014](?=\s))\s*"
)
# Numbering at the start of a line: "1.", "2)", "1.2", "a)", "(iv)", "(b)".
_NUMBERING: Final = re.compile(
    r"^(?:\d{1,3}(?:\.\d{1,3})*[.)]|\d{1,3}(?:\.\d{1,3})+|[a-zA-Z][.)]|\(?[ivxIVX]{1,4}\)"
    r"|\([a-zA-Z0-9]{1,3}\))(?=\s)"
)
# Section numbering on a title: "2.1 First normal form".
_SECTION_NUMBER: Final = re.compile(r"^\d{1,3}(?:\.\d{1,3})+\.?\s")
# The number of a section and its title: "6. Examples", "1.2.4 Concentration", "2 Methods".
_SECTION: Final = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})(\.?)\s+(\S.*)$")
# A sentence that goes on after another one: a paragraph with a title at its start
# ("6.1. Definition. We say that"), not a title.
_NEW_SENTENCE: Final = re.compile(r"[.?!]\s")
# A piece of a formula: no word of three letters or more ("12", "x→0", "2a").
# Sub- and superscripts count as letters or digits in Unicode, so they are named here.
_LONG_WORD: Final = re.compile(r"[^\W\d_\u00b2\u00b3\u00b9\u2070-\u209c]{3,}")
_OPERATOR: Final = re.compile(r"[=+<>|/\u2190-\u21ff\u2200-\u22ff\u00b1\u00d7\u00f7]")
_MAX_PIECES: Final = 6  # how many pieces of a formula to look past
_MATHS_NAME: Final = re.compile(r"(?:lim|max|min|sup|inf|log|exp|sin|cos|tan|cot|sec|csc|det)")
_RELATION: Final = re.compile(r"[=<>\u2190-\u21ff\u2248\u2260-\u2265]")
_CLOSED_NUMBER: Final = re.compile(r"^\w{1,4}\)")  # "4)", which may close a bracket
_SUBSECTION: Final = re.compile(r"^\d{1,2}(?:\.\d{1,2})+\.?\s")
_WORD: Final = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_LAST_LETTERS: Final = re.compile(r"[^\W\d_]+$")
_FIRST_LETTERS: Final = re.compile(r"^[^\W\d_]+")
# A paragraph ending like this is a sentence, not a title.
_SENTENCE_END: Final = re.compile(r"[.,;]$")
_PARAGRAPH_END: Final = re.compile(r"[.!?:;]$")


@dataclass
class DraftNode:
    """A node of the imported tree, before it is saved (it has no id yet)."""

    type: NodeType
    content: str  # the text; for an image, its caption (a display equation's text, or empty)
    source_page: int
    image_path: Path | None = None  # image nodes only
    sources: tuple[Item, ...] = ()  # the lines or image this node was made from
    children: list[DraftNode] = field(default_factory=list)
    # The last page of a slide title merged with its repeats; None if it has none.
    last_page: int | None = None
    marks: Marks = ()  # Formula marks of text set in a maths font (task 7.23)
    graph: str | None = None  # an image node the app draws: a chart of an Office file (9.22)

    @property
    def page_range(self) -> tuple[int, int]:
        """First and last page this node was found on: more than one page for a merged
        slide title, whose ``sources`` hold the lines of every copy."""
        return self.source_page, self.last_page or self.source_page

    def walk(self) -> Iterator[DraftNode]:
        """This node, then its descendants, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass(frozen=True)
class BuildResult:
    nodes: tuple[DraftNode, ...]  # the top level: one chapter, or nothing if there is no text
    removed: tuple[Removed, ...]  # what earlier steps removed, plus this step's


def build_tree(
    result: ExtractResult,
    config: BuildConfig | None = None,
    *,
    keep: Collection[Item] = (),
) -> BuildResult:
    """Turn cleaned pages into a tree under one chapter node.

    Badges and card panels behind text are added to ``removed`` (``decorative_image``),
    after what earlier steps removed on the same page. Images in ``keep`` (compared by
    identity) never are: the student restored them in review.
    """
    config = config or BuildConfig()
    kept = {id(item) for item in keep}
    backgrounds: list[Removed] = []
    stream: list[_Para | Image] = []
    body_size = _body_size(result.pages)
    words = _words(result.pages)
    for page in result.pages:
        behind = _backdrops(page, config) - kept
        backgrounds += [Removed(im, "decorative_image") for im in page.images if id(im) in behind]
        _add_page(stream, [i for i in page.items if id(i) not in behind], body_size, words, config)
    stream = _join_chapter_labels(stream, config)
    removed = tuple(sorted([*result.removed, *backgrounds], key=lambda r: r.page))
    if not any(isinstance(s, _Para) for s in stream):
        return BuildResult(nodes=(), removed=removed)
    return BuildResult(
        nodes=_Builder(stream, config, body_size, _is_deck(result.pages)).build(),
        removed=removed,
    )


def title_key(text: str, config: BuildConfig | None = None) -> str:
    """What two titles must share to be one repeated slide title: their words, case
    ignored, without trailing markers such as "(cont.)" or "(2)"
    (``BuildConfig.continued_patterns``). Empty if nothing but a marker is left."""
    markers = _continued_markers((config or BuildConfig()).continued_patterns)
    previous = None
    while previous != text:
        previous = text
        for marker in markers:
            text = marker.sub("", text)
    return " ".join(re.findall(r"\w+", text.casefold()))


@cache
def _continued_markers(patterns: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    # A marker at the end of the title, after any separating punctuation.
    return tuple(
        re.compile(rf"[\s,:;.\-\u2013\u2014]*(?:{p})\s*$", re.IGNORECASE) for p in patterns
    )


# --- Paragraphs ------------------------------------------------------------------------


@dataclass
class _Para:
    """One or more lines joined into one paragraph: a title, a sentence or a bullet."""

    lines: list[Line]
    text: str  # bullet dropped, wrapped lines joined
    labelled: bool  # started with a bullet or numbering
    maths: list[tuple[int, int]] = field(default_factory=list)  # Formula stretches of text
    # The line whose style is the paragraph's, when it is not the first ("Chapter 1" and the
    # title under it).
    lead: Line | None = None
    table: str = ""  # a table's cells (``Line.table``): then it is no paragraph of text

    @property
    def marks(self) -> Marks:
        return normalise((Mark(a, b, Format.MATH) for a, b in self.maths), len(self.text))

    @property
    def first(self) -> Line:
        return self.lines[0] if self.lead is None else self.lead

    @property
    def page(self) -> int:
        return self.first.page

    @property
    def size(self) -> float:
        return self.first.size

    @property
    def x0(self) -> float:
        return self.first.box[0]

    @property
    def box(self) -> Box:
        boxes = [line.box for line in self.lines if line.page == self.page]
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def letters(self) -> str:
        return "".join(c for c in self.text if c.isalpha())

    @property
    def caps(self) -> bool:
        letters = self.letters  # four or more, so an acronym such as "SQL" is not a label
        return len(letters) >= 4 and letters.isupper()


def _strip_label(text: str) -> tuple[str, bool]:
    """The text without its leading bullets, and whether it had a bullet or numbering."""
    text = text.strip()
    stripped = text
    while match := _BULLET.match(stripped):
        if not match.group():
            break
        stripped = stripped[match.end() :]
    return stripped, stripped != text or bool(_NUMBERING.match(stripped))


def _is_formula(text: str) -> bool:
    """True for maths with no words in it: "|f(x) - 1", "lim", "PV = nRT", never "SQL"."""
    words = _LONG_WORD.findall(text)
    names = [word for word in words if _MATHS_NAME.match(word)]
    return len(names) == len(words) and bool(names or _OPERATOR.search(text))


def _starts_point(para: _Para, text: str) -> bool:
    """True if ``text``, the line after ``para``, starts with a bullet or a number of its own.
    A number that closes a bracket opened before it is none: "(x² -" / "4) we first use"."""
    if not _strip_label(text)[1]:
        return False
    opened = para.text.count("(") > para.text.count(")")
    return not (opened and _CLOSED_NUMBER.match(text.strip()))


def _same_style(a: Line, b: Line, config: BuildConfig) -> bool:
    """True if ``b`` can carry on the sentence of ``a``: one style, or a line that changes
    style on the way (a word in italics, a bold start) and ends as the next one starts."""
    if abs(a.size - b.size) > config.join_size_slack_pt:
        return False
    if a.font == b.font and a.bold == b.bold and a.colour == b.colour:
        return True
    return a.tail is not None and a.tail == b.head


def _wraps(para: _Para, nxt: Line, body_size: float, config: BuildConfig) -> bool:
    """True if ``nxt`` carries on the paragraph ``para`` on the same page."""
    prev = para.lines[-1]
    if not _same_style(prev, nxt, config) or _starts_point(para, nxt.text):
        return False
    # Two equations under each other are two lines. One that is carried on starts with a sign.
    if all(_is_formula(line.text) and _RELATION.search(line.text) for line in (prev, nxt)):
        return False
    # A bullet's wrapped lines are indented to its text; a line back at the bullet's
    # left edge is a new paragraph. Not so for a numbered paragraph whose first line is
    # indented ("   7.1. Definition. If"), nor for a numbered title over two lines.
    if para.labelled and nxt.box[0] < para.x0 + 0.25 * nxt.size:
        indented = nxt.box[0] < para.x0 - 0.5 * nxt.size and not _PARAGRAPH_END.search(para.text)
        title = _SECTION.match(para.text) and prev.size > 1.2 * body_size
        if not indented and not title:
            return False
    height = prev.box[3] - prev.box[1]
    if nxt.box[1] < prev.box[1] + 0.5 * height:  # not below it
        return False
    if nxt.box[1] - prev.box[3] > config.join_gap_em * prev.size:
        return False
    if min(prev.box[2], nxt.box[2]) <= max(prev.box[0], nxt.box[0]):  # side by side
        return False
    # If the first word of the next line would have fitted on this one, this one ended on
    # purpose: a list of short lines, not a wrapped sentence. Titles are broken by hand
    # ("Emerging Trends / in Databases"), so this applies to body-sized text only.
    if prev.size > body_size + config.join_size_slack_pt:
        return True
    words = nxt.text.split()
    width = nxt.box[2] - nxt.box[0]
    per_char = width / max(len(nxt.text), 1)
    if words and is_cjk(words[0][0]):
        # Chinese breaks after any character, so a line that stops short of the next one's
        # end is the last of its paragraph; one indented past it starts a new paragraph.
        em = nxt.size
        return prev.box[2] + 2 * em > nxt.box[2] and nxt.box[0] < prev.box[0] + 1.5 * em
    first_word = per_char * (len(words[0]) + 1) if words else 0.0
    # The first line of a paragraph may be indented, so its end counts as well as its width.
    indented = nxt.box[0] < prev.box[0] and prev.box[2] + first_word > nxt.box[2]
    return indented or (prev.box[2] - prev.box[0]) + first_word > width


def _wraps_over_column(para: _Para, nxt: Line, config: BuildConfig) -> bool:
    """True if a sentence ends one column and goes on at the top of the next."""
    prev = para.lines[-1]
    return (
        len(para.lines) >= 2  # a column of text, not a label beside another
        and nxt.box[0] > prev.box[2]
        and nxt.box[3] < prev.box[1]
        and _same_style(prev, nxt, config)
        and not _starts_point(para, nxt.text)
        and not _PARAGRAPH_END.search(prev.text.strip())
        and nxt.text.strip()[:1].islower()
    )


def _wraps_over_page(prev: Line, nxt: Line, config: BuildConfig) -> bool:
    """True if a sentence ends one page and goes on at the top of the next."""
    return (
        nxt.page == prev.page + 1
        and _same_style(prev, nxt, config)
        and not _strip_label(nxt.text)[1]
        and not _PARAGRAPH_END.search(prev.text.strip())
        and nxt.text.strip()[:1].islower()
    )


def _words(pages: Sequence[Page]) -> frozenset[str]:
    """Every word written on one line somewhere in the document, in lower case. The halves of
    a word broken at the end of a line are in it too, which does no harm."""
    return frozenset(
        word.casefold()
        for page in pages
        for line in page.lines
        for word in _WORD.findall(line.text)
    )


def _broken_word(text: str, more: str, words: frozenset[str]) -> bool:
    """True if the hyphen at the end of ``text`` only breaks a word over two lines: the whole
    word is elsewhere in the document ("inter-" "sects"), and never with that hyphen."""
    left, right = _LAST_LETTERS.search(text[:-1]), _FIRST_LETTERS.search(more)
    if left is None or right is None:
        return False
    a, b = left.group().casefold(), right.group().casefold()
    return a + b in words and f"{a}-{b}" not in words


def _join(text: str, more: str, words: frozenset[str] = frozenset()) -> str:
    more = more.strip()
    if len(text) >= 2 and text.endswith("-") and text[-2].isalpha() and more[:1].islower():
        if _broken_word(text, more, words):
            return text[:-1] + more
        return text + more  # a hyphen of its own, as far as the document tells: "multi-" "store"
    if (text and is_cjk(text[-1])) or (more and is_cjk(more[0])):
        return text + more  # no spaces between Chinese words
    if _CLOSED_NUMBER.match(more) and text.endswith(("\u2212", "+", "/", "=")):
        return text + more  # inside brackets: "(x + " "4) we"
    return f"{text} {more}"


def _shifted(
    spans: Sequence[tuple[int, int]], cut: int, length: int, shift: int
) -> list[tuple[int, int]]:
    """``spans`` of a line without its first ``cut`` characters, kept within ``length``
    characters after that, then moved ``shift`` along (where they land in the paragraph)."""
    moved = ((max(a - cut, 0), min(b - cut, length)) for a, b in spans)
    return [(a + shift, b + shift) for a, b in moved if b > a]


def _is_deck(pages: Sequence[Page]) -> bool:
    """True for slides: most pages are wider than tall, or slides printed on taller pages."""
    wide = sum(page.width > page.height or any(page.inset) for page in pages)
    return 2 * wide > len(pages)


def _body_size(pages: Sequence[Page]) -> float:
    """The size most of the document's text is set in."""
    sizes: Counter[float] = Counter()
    for page in pages:
        for line in page.lines:
            sizes[line.size] += len(line.text)
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _join_chapter_labels(
    stream: Sequence[_Para | Image], config: BuildConfig
) -> list[_Para | Image]:
    """``stream`` with a line that is only "Chapter 3" joined to the title right under it."""
    labels = [re.compile(rf"(?:{p})\s*[.:]?", re.IGNORECASE) for p in config.chapter_patterns]
    result: list[_Para | Image] = []
    for item in stream:
        label = result[-1] if result else None
        if (
            isinstance(item, _Para)
            and isinstance(label, _Para)
            and not item.table
            and any(r.fullmatch(label.text) for r in labels)
            and item.page == label.page
            and item.size >= label.size
            and item.words <= config.title_max_words
            and not item.labelled
            and not _SENTENCE_END.search(item.text)
            and -label.size <= item.box[1] - label.box[3] <= config.kicker_gap_em * item.size
            and (item.size > label.size or item.first.bold)
        ):
            shift = len(label.text) + 1
            result[-1] = _Para(
                lines=[*label.lines, *item.lines],
                text=f"{label.text} {item.text}",
                labelled=False,
                maths=[*label.maths, *((a + shift, b + shift) for a, b in item.maths)],
                lead=item.first,
            )
        else:
            result.append(item)
    return result


def _add_page(
    stream: list[_Para | Image],
    items: Sequence[Item],
    body_size: float,
    words: frozenset[str],
    config: BuildConfig,
) -> None:
    for index, item in enumerate(items):
        if isinstance(item, Image):
            stream.append(item)
            continue
        if not item.text.strip():
            continue
        if item.table:
            text = item.text.strip()
            stream.append(_Para(lines=[item], text=text, labelled=False, table=item.table))
            continue
        last = stream[-1] if stream else None
        if isinstance(last, _Para) and not last.table:
            prev = last.lines[-1]
            joins = (
                _wraps(last, item, body_size, config) or _wraps_over_column(last, item, config)
                if prev.page == item.page
                else index == 0 and _wraps_over_page(prev, item, config)
            )
            if joins:
                last.lines.append(item)
                joined = _join(last.text, item.text, words)
                more = item.text.strip()
                lead = len(item.text) - len(item.text.lstrip())
                at = len(joined) - len(more)
                added = _shifted(item.maths, lead, len(more), at)
                # A formula running on from the line before is one formula (the joining
                # space is inside it, as a space between maths characters is).
                if (
                    last.maths
                    and added
                    and last.maths[-1][1] == len(last.text)
                    and added[0][0] == at
                ):
                    added[0] = (last.maths.pop()[0], added[0][1])
                last.maths += added
                last.text = joined
                continue
        text, labelled = _strip_label(item.text)
        if text:
            # _strip_label keeps the end of the text: what it took is at the start.
            cut = len(item.text.rstrip()) - len(text)
            maths = _shifted(item.maths, cut, len(text), 0)
            stream.append(_Para(lines=[item], text=text, labelled=labelled, maths=maths))


# --- Badges and panels behind text --------------------------------------------------------------


def _inside(inner: Box, outer: Box, slack: float) -> bool:
    return (
        inner[0] >= outer[0] - slack
        and inner[1] >= outer[1] - slack
        and inner[2] <= outer[2] + slack
        and inner[3] <= outer[3] + slack
    )


def _area(box: Box) -> float:
    return max(box[2] - box[0], 0.0) * max(box[3] - box[1], 0.0)


def _overlap(a: Box, b: Box) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _backdrops(page: Page, config: BuildConfig) -> set[int]:
    """id() of the images that are only a backdrop for text: a badge or a card panel.

    A line is on the topmost image drawn before it that holds the whole line. Neither kind
    may be one part of a bigger picture (another image covering most of it).

    - A badge has exactly one line on it, centred, and is small: a small share of the page
      and a few lines tall.
    - A panel is plain (nearly one colour) and has two or more lines on it, in two or more
      styles: a card's title and its text.

    Diagrams with labels on top stay images: they are not plain, or hold one label.
    """
    slack = config.cover_slack_pt
    labels: dict[int, list[Line]] = {}
    for line in page.lines:
        under = [im for im in page.images if im.z < line.z and _inside(line.box, im.box, slack)]
        if under:
            labels.setdefault(id(max(under, key=lambda im: im.z)), []).append(line)
    found: set[int] = set()
    for image in page.images:
        on = labels.get(id(image), [])
        if not on or _is_part(image, page.images, config):
            continue
        badge = len(on) == 1 and _is_badge(image, on[0], page, config)
        if badge or _is_panel(image, on, config):
            found.add(id(image))
    return found


def _is_part(image: Image, images: Sequence[Image], config: BuildConfig) -> bool:
    """True if another image covers most of this one: they make one picture together."""
    area = _area(image.box)
    return any(
        other is not image and _overlap(image.box, other.box) >= config.badge_part_share * area
        for other in images
    )


def _is_badge(image: Image, label: Line, page: Page, config: BuildConfig) -> bool:
    box, text = image.box, label.box
    width, height = box[2] - box[0], box[3] - box[1]
    centred = (
        abs((box[0] + box[2]) / 2 - (text[0] + text[2]) / 2) <= config.badge_centre_share * width
        and abs((box[1] + box[3]) / 2 - (text[1] + text[3]) / 2)
        <= config.badge_centre_share * height
    )
    small = _area(box) <= config.badge_max_page_share * page.width * page.height
    short = height <= config.badge_max_height_lines * (text[3] - text[1])
    return centred and small and short


def _is_panel(image: Image, lines: Sequence[Line], config: BuildConfig) -> bool:
    styles = {(line.font, line.bold, line.colour, round(line.size)) for line in lines}
    return (
        len(lines) >= 2 and len(styles) >= 2 and image.plain_share >= config.panel_min_plain_share
    )


# --- Building --------------------------------------------------------------------------

_Kind = Literal["chapter", "title", "body"]


@dataclass
class _Info:
    title: bool = False
    kicker: bool = False
    section: bool = False  # a kicker above the page's main title
    depth: int = 0  # of a numbered section: 1 for "6.", 3 for "1.2.4"; 0 for any other
    slide: bool = False  # the page's main title: its first title, set largest on the page
    prom: float = 0.0  # a title's rank: its size, or just above the title it labels


@dataclass
class _Entry:
    node: DraftNode
    kind: _Kind
    para: _Para | None


class _Builder:
    def __init__(
        self,
        stream: list[_Para | Image],
        config: BuildConfig,
        body_size: float = 0.0,
        deck: bool = True,
    ) -> None:
        self.stream = stream
        self.deck = deck
        self.pictured: Sequence[bool] = ()  # whether a picture comes after each paragraph
        self.slides = True  # a page's largest title is a slide title: not with numbered sections
        self.body_size = body_size
        self.config = config
        self.paras = [s for s in stream if isinstance(s, _Para)]
        self.info: dict[int, _Info] = {id(p): _Info() for p in self.paras}
        self.para_of: dict[int, _Para] = {}  # id(node) -> paragraph, for title nodes
        colours: Counter[str] = Counter()
        for p in self.paras:
            colours[p.first.colour] += len(p.text)
        self.body_colour = colours.most_common(1)[0][0]

    # -- Ranks --

    def _step(self, size: float) -> float:
        return max(self.config.size_step_pt, self.config.size_step_share * size)

    def _larger(self, a: float, b: float) -> bool:
        return a > b + self._step(b)

    def _emphasis(self, p: _Para) -> int:
        return int(p.first.bold) + int(p.first.colour != self.body_colour) + 2 * int(p.caps)

    def _short(self, p: _Para) -> bool:
        return (
            len(p.letters) >= 2
            and p.words <= self.config.title_max_words
            and not _SENTENCE_END.search(p.text)
        )

    def _sub_point(self, parent: _Para, child: _Para) -> bool:
        """True if ``child`` is a bullet or numbered point under the line ``parent``."""
        if not child.labelled:
            return False
        if _SUBSECTION.match(child.text) and not parent.text.endswith(":"):
            return False  # "6.2. Try", a paragraph of section 6: the line before does not hold it
        if parent.text.endswith(":") and child.x0 >= parent.x0 - self.config.cover_slack_pt:
            return True
        indent = child.x0 - parent.x0
        return (
            self.config.indent_min_em * child.size
            <= indent
            <= self.config.indent_max_em * child.size
            and child.x0 < parent.box[2]
        )

    def _after(self, paras: Sequence[_Para], i: int) -> _Para | None:
        """The paragraph a title at ``i`` is compared with: the next one, past the pieces of a
        formula it may end in ("Molar mass = m" over a small "M")."""
        after = paras[i + 1] if i + 1 < len(paras) else None
        last = self.deck and after is not None and after.page != paras[i].page
        if last and i > 0 and paras[i - 1].page == paras[i].page and not self.pictured[i]:
            # The last text of a slide has nothing under it, unless it is the slide's only
            # text (its title, over a picture).
            return None
        if (
            after is None
            or _LONG_WORD.search(after.text)
            or not self._larger(paras[i].size, after.size)
        ):
            return after
        near = paras[i].box[3] + 0.5 * paras[i].size
        if after.page != paras[i].page or after.box[1] > near:
            return after  # small text of its own, not the lower half of a fraction
        for other in paras[i + 2 : i + 2 + _MAX_PIECES]:
            if other.page != paras[i].page:
                break
            if _LONG_WORD.search(other.text):
                return other
        return after

    def _is_title(self, p: _Para, nxt: _Para | None) -> bool:
        if nxt is None or p.table or not self._short(p):
            return False
        if nxt.table:
            nxt_size = min(nxt.size, self.body_size) if self.body_size else nxt.size
            return self._larger(p.size, nxt_size) or self._emphasis(p) > self._emphasis(nxt)
        numbered = _SECTION.match(p.text)
        if numbered and _NEW_SENTENCE.search(numbered.group(3)):
            return False  # "1.1. Definition. If f is", the start of a paragraph
        if self._larger(p.size, nxt.size):
            if _is_formula(p.text):
                return False  # a formula with small print after it: "|f(x) - 1", "lim x→0"
            # A bullet set larger than an indented bullet under it, in the same colour and
            # weight, is a point with a sub-point, not a title.
            plain = p.first.colour == nxt.first.colour and p.first.bold == nxt.first.bold
            return not (plain and p.labelled and self._sub_point(p, nxt))
        return not self._larger(nxt.size, p.size) and self._emphasis(p) > self._emphasis(nxt)

    def _is_kicker(self, p: _Para, nxt: _Para | None) -> bool:
        c = self.config
        return (
            nxt is not None
            and not p.table
            and self.info[id(nxt)].title
            and p.caps
            and p.words <= c.kicker_max_words
            and nxt.page == p.page
            and nxt.size >= c.kicker_size_ratio * p.size
            and nxt.box[1] >= p.box[1]
            and nxt.box[1] - p.box[3] <= c.kicker_gap_em * nxt.size
        )

    def _label(self, p: _Para) -> bool:
        """A small all-caps label that does not name a section."""
        return p.caps and p.words <= self.config.kicker_max_words and not self.info[id(p)].section

    def _same_level(self, a: _Para, b: _Para) -> bool:
        """True if two titles are in one style, so they sit at one level. Slide titles
        always are, even when their colour or size changes from slide to slide."""
        ia, ib = self.info[id(a)], self.info[id(b)]
        if ia.depth and ib.depth:
            return ia.depth == ib.depth
        if ia.slide and ib.slide:
            return True
        if ia.depth or ib.depth:
            return self._one_style(a, b)
        if self._label(a) and self._label(b):
            return (
                a.first.bold == b.first.bold
                and abs(a.size - b.size) <= self.config.label_size_slack_pt
            )
        if self._label(a) != self._label(b):
            return False
        return self._one_style(a, b)

    def _one_style(self, a: _Para, b: _Para) -> bool:
        small, large = sorted((a.size, b.size))
        return (
            a.first.font == b.first.font
            and a.first.bold == b.first.bold
            and a.first.colour == b.first.colour
            and a.caps == b.caps
            and self.info[id(a)].kicker == self.info[id(b)].kicker
            and large <= small * (1 + self.config.same_style_size_share)
        )

    def _outranks(self, a: _Para, b: _Para) -> bool:
        """True if title ``a`` can hold title ``b``. A numbered section holds deeper sections,
        and titles with no number unless they are larger."""
        ia, ib = self.info[id(a)], self.info[id(b)]
        if ia.depth and ib.depth:
            return ia.depth < ib.depth
        if ia.depth:
            return not self._same_level(a, b) and not self._larger(ib.prom, a.size)
        return not self._same_level(a, b) and self._larger(
            self.info[id(a)].prom, self.info[id(b)].prom
        )

    def _find_sections(self, paras: Sequence[_Para]) -> None:
        """Set ``depth`` of the numbered section titles: short, and bold or larger than the
        text. "1.2 Moles" is one by itself; "6. Examples" could be a point of a list, so its
        style must count on in the document ("7. ..."), or hold deeper sections ("6.1 ...")."""
        found: list[tuple[_Para, tuple[int, ...]]] = []
        for p in paras:
            match = _SECTION.match(p.text)
            if (
                match is None
                or p.table
                or p.words > self.config.title_max_words
                or _SENTENCE_END.search(p.text)
            ):
                continue
            number, dot, title = match.groups()
            parts = tuple(int(n) for n in number.split("."))
            letters = [c for c in title if c.isalpha()]
            if (
                len(letters) < (1 if len(parts) > 1 else 2)
                or not title[0].isalnum()
                or (not dot and len(parts) == 1 and letters[0].islower())
                or _NEW_SENTENCE.search(title)
                or "=" in title
                or not (p.first.bold or self._larger(p.size, self.body_size))
            ):
                continue
            found.append((p, parts))
        # Points right after one another are a list, not sections.
        at = {id(p): i for i, p in enumerate(paras)}
        single = {at[id(p)]: parts[0] for p, parts in found if len(parts) == 1}
        points = {
            i for i, n in single.items() if single.get(i + 1) == n + 1 or single.get(i - 1) == n - 1
        }
        found = [(p, parts) for p, parts in found if at[id(p)] not in points]
        deeper = {parts[0] for _, parts in found if len(parts) > 1}
        numbers: dict[tuple[str, bool, str, float], set[int]] = {}
        for p, parts in found:
            if len(parts) == 1:
                style = (p.first.font, p.first.bold, p.first.colour, p.size)
                numbers.setdefault(style, set()).add(parts[0])
        for p, parts in found:
            if len(parts) == 1:
                style = (p.first.font, p.first.bold, p.first.colour, p.size)
                n = parts[0]
                if n not in deeper and not {n - 1, n + 1} & numbers[style]:
                    continue
            self.info[id(p)].depth = len(parts)

    def _classify(
        self, paras: Sequence[_Para], images_after: Sequence[bool], chapter: _Para
    ) -> None:
        nxt: list[_Para | None] = [*paras[1:], None]
        self.pictured = images_after
        self._find_sections([chapter, *paras])
        if any(self.info[id(p)].depth for p in paras) and not self.deck:
            self.slides = False
        for i, p in enumerate(paras):
            self.info[id(p)].title = self.info[id(p)].depth > 0 or self._is_title(
                p, self._after(paras, i)
            )
        largest: dict[int, float] = {}
        for p in paras:
            largest[p.page] = max(largest.get(p.page, 0.0), p.size)
        for p, n in zip(paras, nxt, strict=True):
            info = self.info[id(p)]
            info.prom = p.size
            if n is not None and self._is_kicker(p, n):
                info.title = info.kicker = True
                info.section = n.size >= largest[p.page] - self.config.join_size_slack_pt
        for p, n in zip(paras, nxt, strict=True):
            info = self.info[id(p)]
            if info.kicker and n is not None:
                info.prom = n.size + self._step(n.size) + 0.5
        # A title must have something under it: one followed straight away by a title it
        # cannot hold is body text after all.
        for i in range(len(paras) - 2, -1, -1):
            p, n = paras[i], paras[i + 1]
            if (
                self.info[id(p)].title
                and self.info[id(p)].depth < 2
                and self.info[id(n)].title
                and not images_after[i]
                and not self._outranks(p, n)
            ):
                self.info[id(p)].title = self.info[id(p)].kicker = False
                self.info[id(p)].depth = 0
        seen: set[int] = set()
        for p in paras:
            info = self.info[id(p)]
            if p.page in seen or info.kicker:
                continue
            seen.add(p.page)
            info.slide = (
                self.slides
                and info.title
                and p.size >= largest[p.page] - self.config.join_size_slack_pt
            )

    # -- Placing --

    def build(self) -> tuple[DraftNode, ...]:
        chapter_para, before, rest = self._split_chapter()
        chapter = DraftNode(
            type=NodeType.CHAPTER,
            content=chapter_para.text,
            marks=chapter_para.marks,
            source_page=chapter_para.page,
            sources=tuple(chapter_para.lines),
        )
        for item in before:
            chapter.children.append(self._leaf(item))

        paras = [s for s in rest if isinstance(s, _Para)]
        images_after = []
        for i, s in enumerate(rest):
            if isinstance(s, _Para):
                after = rest[i + 1] if i + 1 < len(rest) else None
                # A picture on the next slide is that slide's.
                images_after.append(
                    isinstance(after, Image) and (after.page == s.page or not self.deck)
                )
        self._classify(paras, images_after, chapter_para)

        following = {id(p): n for p, n in pairwise(paras)}
        stack = [_Entry(chapter, "chapter", None)]
        pending: list[Image] = []
        page, at_top = 0, True  # at_top: only merged repeats so far on this page
        for item in rest:
            if isinstance(item, Image):
                pending.append(item)
                continue
            if item.table:  # under the open title, after what is there
                self._flush(stack, pending)
                while stack[-1].kind == "body":
                    stack.pop()
                stack[-1].node.children.append(self._leaf(item))
                continue
            if item.page != page:
                page, at_top = item.page, True
            repeat = self._repeat_of(stack, item, at_top)
            if repeat is not None:
                self._merge(stack, repeat, item, following.get(id(item)), pending)
                continue
            at_top = False
            if self.info[id(item)].title:
                parent = self._title_parent(stack, item)
                # A picture right above a title on its page goes with it, not with the
                # block before it.
                if pending and pending[-1].page == item.page:
                    del stack[parent + 1 :]
                    self._attach_images(stack[-1].node, pending)
                else:
                    self._flush(stack, pending)
                    parent = min(parent, len(stack) - 1)
                del stack[parent + 1 :]
                node = DraftNode(
                    type=NodeType.BLOCK,
                    content=item.text,
                    marks=item.marks,
                    source_page=item.page,
                    sources=tuple(item.lines),
                )
                self.para_of[id(node)] = item
                stack[-1].node.children.append(node)
                stack.append(_Entry(node, "title", item))
            else:
                self._flush(stack, pending)
                parent = self._body_parent(stack, item)
                del stack[parent + 1 :]
                node = self._leaf(item)
                stack[-1].node.children.append(node)
                stack.append(_Entry(node, "body", item))
        self._flush(stack, pending)
        self._name_headings(chapter)
        return self._split_sections(chapter, chapter_para)

    def _split_sections(self, chapter: DraftNode, para: _Para) -> tuple[DraftNode, ...]:
        """The chapter, or a chapter for each section when the document has no title of its own:
        its first line is the title of section 1, and "2 Permutations" does not go under it."""
        if self.deck or not self.info[id(para)].depth:
            return (chapter,)
        chapters = [chapter]
        children, chapter.children = chapter.children, []
        for child in children:
            own = self.para_of.get(id(child))
            if own is not None and self.info[id(own)].depth == 1 and self._same_level(own, para):
                child.type = NodeType.CHAPTER
                chapters.append(child)
            else:
                chapters[-1].children.append(child)
        return tuple(chapters)

    def _split_chapter(self) -> tuple[_Para, list[_Para | Image], list[_Para | Image]]:
        """The chapter title, what comes before it on its page, and everything after it."""
        first_page = self.paras[0].page
        candidates = [p for p in self.paras if p.page == first_page and not p.table]
        if not candidates:  # only a table there
            first_page = next((p.page for p in self.paras if not p.table), first_page)
            candidates = [p for p in self.paras if p.page == first_page]
        patterns = [re.compile(p, re.IGNORECASE) for p in self.config.chapter_patterns]
        named = [
            p
            for p in candidates
            if p.words <= self.config.title_max_words and any(r.match(p.text) for r in patterns)
        ]
        with_letters = [p for p in candidates if p.letters] or candidates
        chapter = named[0] if named else max(with_letters, key=lambda p: p.size)
        index = next(i for i, s in enumerate(self.stream) if s is chapter)
        return chapter, self.stream[:index], self.stream[index + 1 :]

    def _leaf(self, item: _Para | Image) -> DraftNode:
        if isinstance(item, _Para) and item.table:
            return DraftNode(
                type=NodeType.TABLE,
                content=item.table,
                source_page=item.page,
                sources=tuple(item.lines),
            )
        if isinstance(item, Image):
            return DraftNode(
                type=NodeType.IMAGE,
                content=item.caption,
                source_page=item.page,
                image_path=item.path,
                sources=(item,),
            )
        return DraftNode(
            type=NodeType.LINE,
            content=item.text,
            marks=item.marks,
            source_page=item.page,
            sources=tuple(item.lines),
        )

    def _attach_images(self, parent: DraftNode, pending: list[Image]) -> None:
        parent.children += [self._leaf(image) for image in pending]
        pending.clear()

    def _flush(self, stack: list[_Entry], pending: list[Image]) -> None:
        """Put waiting pictures under the innermost open title, after its lines."""
        if not pending:
            return
        while stack[-1].kind == "body":
            stack.pop()
        self._attach_images(stack[-1].node, pending)

    def _title_parent(self, stack: Sequence[_Entry], p: _Para) -> int:
        """Index in ``stack`` of the entry a new title goes under."""
        # A title in the same style as an open one is its sibling.
        for i in range(len(stack) - 1, 0, -1):
            e = stack[i]
            if e.kind == "title" and e.para is not None and self._same_level(e.para, p):
                return max(j for j in range(i) if stack[j].kind != "body")
        for i in range(len(stack) - 1, -1, -1):
            e = stack[i]
            if e.kind == "chapter":
                return i
            if e.kind == "title" and e.para is not None and self._outranks(e.para, p):
                return i
        return 0

    # -- Repeated slide titles --

    def _repeat_of(self, stack: Sequence[_Entry], p: _Para, at_top: bool) -> int | None:
        """Index in ``stack`` of the open title that the title ``p`` repeats, or None.

        ``p`` must be its slide's title or the kicker above it, or come first on its page
        after repeats already merged (a subtitle repeated under a repeated slide title).
        Only the innermost open title in ``p``'s style is compared, so a different title
        in between, which closes it, stops the merge."""
        info = self.info[id(p)]
        if not self.config.merge_repeated_titles or not info.title:
            return None
        if not (info.slide or info.section or info.depth or at_top):
            return None
        key = title_key(p.text, self.config)
        if not key:
            return None
        for i in range(len(stack) - 1, 0, -1):
            e = stack[i]
            if e.kind != "title" or e.para is None:
                continue
            if self._same_level(e.para, p) or self._same_kicker(e.para, p):
                later = e.node.page_range[1] < p.page
                return i if later and title_key(e.para.text, self.config) == key else None
        return None

    def _same_kicker(self, a: _Para, b: _Para) -> bool:
        """True if both are kickers in one font, weight and size, whether or not each one
        names a section (``_same_level`` keeps those apart)."""
        return (
            self.info[id(a)].kicker
            and self.info[id(b)].kicker
            and a.first.font == b.first.font
            and a.first.bold == b.first.bold
            and abs(a.size - b.size) <= self.config.label_size_slack_pt
        )

    def _merge(
        self,
        stack: list[_Entry],
        index: int,
        p: _Para,
        nxt: _Para | None,
        pending: list[Image],
    ) -> None:
        """Merge the repeated title ``p`` into the open title at ``stack[index]``."""
        node = stack[index].node
        if pending and pending[-1].page == p.page:
            del stack[index + 1 :]  # a picture above the repeat starts the slide's part
            self._attach_images(node, pending)
        else:
            self._flush(stack, pending)
        node.last_page = p.page
        node.sources += tuple(p.lines)
        # Titles after the repeat find their level among the titles still open; lines go
        # straight under the merged title.
        if nxt is None or not self.info[id(nxt)].title:
            del stack[index + 1 :]

    def _body_parent(self, stack: Sequence[_Entry], p: _Para) -> int:
        """Index in ``stack`` of the entry a body paragraph goes under."""
        for i in range(len(stack) - 1, -1, -1):
            e = stack[i]
            if e.kind != "body":
                return i
            if e.para is not None and self._sub_point(e.para, p):
                return i
        return 0

    def _name_headings(self, chapter: DraftNode) -> None:
        """Titles under the chapter that hold titles are headings, and so are titles there
        in the same style. Under a heading, numbered titles ("2.1") follow the same rule.
        A numbered section there is always a heading, unless its print is smaller than the
        text's. Other titles stay blocks."""

        def holds_titles(node: DraftNode) -> bool:
            return any(id(child) in self.para_of for child in node.children)

        def holds_sections(node: DraftNode) -> bool:
            return any(
                id(child) in self.para_of and self.info[id(self.para_of[id(child)])].depth
                for child in node.children
            )

        def mark(titles: list[DraftNode]) -> None:
            holding = [t for t in titles if holds_titles(t)]
            for node in titles:
                para = self.para_of[id(node)]
                if (self.info[id(para)].depth and para.size >= self.body_size) or any(
                    h is node or self._same_level(self.para_of[id(h)], self.para_of[id(node)])
                    for h in holding
                ):
                    node.type = NodeType.HEADING
                    mark(
                        [
                            c
                            for c in node.children
                            if id(c) in self.para_of
                            and (
                                _SECTION_NUMBER.match(c.content)
                                or self.info[id(self.para_of[id(c)])].depth
                                or holds_sections(c)
                            )
                        ]
                    )

        mark([c for c in chapter.children if id(c) in self.para_of])
