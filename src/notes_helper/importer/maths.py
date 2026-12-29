"""Display equations: find the maths on a page that plain text cannot hold (fractions, limits
under "lim", sums with limits, matrices, conditions above a reaction arrow), so the importer can
take it as a picture of the page with its text as the caption (task 7.3). Must not import Qt.

PDFium reads such an equation as many short lines: a numerator, a fraction's middle row and its
denominator, a "lim" with "x→2" under it. Those pieces are what this module looks for:

- **Maths lines.** A line can be part of an equation when it is not prose: fewer than
  ``prose_words`` words of two or more letters in a text font (operator names such as "lim" and
  "sin" do not count, nor letters in a maths font such as CMMI or Cambria Math), and fewer than
  ``prose_letters`` such letters. A line in a monospace font is code, never maths.
- **Pieces join** when they touch or nearly do: at most ``join_gap_em`` apart up and down and
  ``side_gap_em`` apart sideways. An equation number ("(1.2)") on the same row joins from any
  distance, as long as nothing else lies between.
- **Stacking** makes a group an equation that text cannot hold. One of:
  - a *limit*: a smaller piece right above or below a larger one, over or under it
    ("x→2" under "lim", "H₂O" over an arrow, "k-1" over "∑");
  - a *fraction*: two pieces one above the other, centred on each other, with a third piece
    beside them whose middle lies between theirs (the "=" row, a tall bracket, a "∫").
  Rows that are only lines one under another (an aligned derivation, a table) are not stacked.
- **Set off from the text.** A line right under a prose line, at line spacing and starting
  where it starts, is the wrapped end of a sentence, not part of an equation.
- **Maths, on its own lines.** The group holds a maths character (a maths font, or a symbol
  such as = + → ∑ ∫ or a Greek letter), and no prose line sits on the same row beside it: a
  fraction inside a sentence stays text, as inline maths does.

Coordinates are points on the page, ``(x0, top, x1, bottom)``, with y growing downwards.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from notes_helper.importer.items import Box

# Base font names (no subset prefix) of maths fonts: TeX's Computer Modern and Latin Modern
# maths, the AMS and other TeX symbol fonts, Times-style maths (txfonts, newtx, mathptmx),
# Symbol, MT Extra, and anything called "Math" (Cambria Math, STIX Two Math, Latin Modern Math).
_MATHS_FONT: Final = re.compile(
    r"^(?:cm(?:mi|sy|ex|bsy|mib)\d|lmmath|msam|msbm|eufm|eusm|rsfs|esint|wasy|stmary"
    r"|(?:n|r|z)?tx(?:mi|sy|ex)|px(?:mi|sy|ex)|rtxm|mtmi|mtsy|mtex|euclid|mt\s*extra"
    r"|symbol|standardsym)|math",
    re.IGNORECASE,
)
_MONOSPACE: Final = re.compile(
    r"mono|courier|consol|menlo|inconsolata|cmtt|lmtt|sfmono|code", re.IGNORECASE
)
# Maths symbols: = + < > and the minus and times signs, ± √ ∞ ∂ ∇ ∑ ∏ ∫ ≤ ≥ ≠ ≈ ≡ ∝ ∈ ⊂ ∩ ∀ ∃
# ⇒ → ⇌, primes, and their kin.
_MATHS_SYMBOLS: Final = frozenset(
    "=+\u2212\u00b1\u2213\u00d7\u00f7\u00b7\u2217\u2218\u221a\u221b\u221c\u221e"
    "\u2202\u2207\u2206\u2211\u220f\u2210\u222b\u222c\u222d\u222e<>\u2264\u2265"
    "\u2266\u2267\u2260\u2248\u2261\u2243\u2245\u221d\u223c\u226a\u226b\u2208\u2209\u220b"
    "\u2282\u2283\u2286\u2287\u222a\u2229\u2205\u2200\u2203\u00ac\u2227\u2228\u21d2\u21d0"
    "\u21d4\u2192\u2190\u2194\u21cc\u21cb\u21c0\u21c1\u27f6\u27f5\u27f9\u27f8\u27f7\u21a6"
    "\u2295\u2297\u22a5\u2225\u2032\u2033"
)
# Operator names set in upright letters that are maths, not words.
_OPERATORS: Final = frozenset(
    {
        "lim",
        "liminf",
        "limsup",
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "sinh",
        "cosh",
        "tanh",
        "arcsin",
        "arccos",
        "arctan",
        "log",
        "ln",
        "lg",
        "exp",
        "max",
        "min",
        "sup",
        "inf",
        "det",
        "arg",
        "deg",
        "dim",
        "ker",
        "hom",
        "mod",
        "gcd",
        "lcm",
        "tr",
        "sgn",
        "pr",
        "dx",
        "dy",
        "dz",
        "dt",
        "du",
    }
)
# A list item: a bullet, then a space. Its maths is inline maths in a point of a list.
_BULLET: Final = re.compile(
    "^\\s*[\u2022\u25aa\u25ab\u25e6\u2023\u2043\u2219\u25cf\u25cb\u25a0\u25a1\u25ba\u25b8\u25b6\u27a2\u27a4\u2713\u2714\u2013\u2014*-]\\s"
)
# An equation number at the end of its row: "(3)", "(1.2)", "(2.4a)".
_EQUATION_NUMBER: Final = re.compile(r"^\(\d{1,3}(?:\.\d{1,3}){0,2}[a-z]?\)$")


@dataclass(frozen=True)
class MathsConfig:
    """Thresholds. Those ending in ``_em`` are multiples of the larger piece's size."""

    # A line with this many words of text, or this many letters in them, is prose.
    prose_words: int = 3
    prose_letters: int = 12
    # A line at most this far under a prose line, starting at most ``paragraph_indent_em``
    # from where it starts, is the end of that paragraph: display equations are set off by
    # more space, or centred.
    paragraph_gap_em: float = 0.25
    paragraph_indent_em: float = 2.0
    # Pieces of one equation are at most this far apart up and down, and sideways (TeX sets
    # a condition about 1.8 em after its value). An equation number on the row joins from
    # any distance.
    join_gap_em: float = 0.5
    side_gap_em: float = 2.0
    # A limit is at most this share of the size of the piece it sits on.
    limit_size_ratio: float = 0.85
    # Two parts of a fraction are centred on each other within this share of the wider one
    # (plus a point), and the piece beside them is at most ``side_gap_em`` away.
    centre_share: float = 0.2
    # The piece beside them has its middle at least this far inside theirs.
    between_em: float = 0.25
    # A prose line on the same row at most this far away makes the maths inline.
    inline_gap_em: float = 1.0


@dataclass(frozen=True)
class MathsChar:
    """One character of a line: enough to tell maths from prose."""

    text: str
    font: str  # base font name, without a subset prefix
    space_before: bool = False  # a word space comes before it


@dataclass(frozen=True)
class MathsLine:
    """A line as the extractor built it, upright, on the page."""

    text: str
    box: Box
    size: float
    chars: tuple[MathsChar, ...]


@dataclass(frozen=True)
class Region:
    """One display equation: the lines it is made of, its box, and its text."""

    lines: tuple[int, ...]  # indexes into the lines given to ``find_regions``, in reading order
    box: Box  # the union of the lines' boxes

    def caption(self, lines: Sequence[MathsLine]) -> str:
        """The equation's text, in reading order (see ``reading_order``)."""
        return caption(lines, self.lines)


def caption(lines: Sequence[MathsLine], order: Sequence[int]) -> str:
    """The text of ``lines[i]`` for each ``i`` in ``order``, one space between them. Maths
    letters (U+1D400 to U+1D7FF, such as Cambria Math's italic "Set") become plain letters,
    so search finds them; sub- and superscripts stay as they are."""
    text = " ".join(" ".join(lines[i].text.split()) for i in order).strip()
    return "".join(
        unicodedata.normalize("NFKC", c) if 0x1D400 <= ord(c) <= 0x1D7FF else c for c in text
    )


def is_maths_font(font: str) -> bool:
    return bool(_MATHS_FONT.search(font))


def is_maths_char(char: MathsChar) -> bool:
    """A character in a maths font, a maths symbol, a Greek letter or a maths letter."""
    code = ord(char.text[0]) if char.text else 0
    return (
        is_maths_font(char.font)
        or char.text in _MATHS_SYMBOLS
        or 0x391 <= code <= 0x3C9
        or 0x1D400 <= code <= 0x1D7FF
    )


def _formula_like(text: str) -> bool:
    """A maths-font run worth a Formula mark: a letter or a maths symbol in it, not only
    digits and punctuation (a page number or a comma set in CMR inside prose)."""
    return any(c.isalpha() or c in _MATHS_SYMBOLS or 0x1D400 <= ord(c) <= 0x1D7FF for c in text)


_ITALIC_FONT: Final = re.compile(r"ital|oblique|-it$|-it\b|^cmmi", re.IGNORECASE)
# Computer Modern and Latin Modern text fonts: LaTeX's maths digits and brackets when the
# body text is in another font (Times with mathptmx, say). See ``document_maths_fonts``.
_TEX_TEXT_FONT: Final = re.compile(r"^(?:cmr\d|lmroman\d+-regular)", re.IGNORECASE)


def _is_script(char: str) -> bool:
    """A Unicode sub- or superscript (``scripts`` turns a PDF's small raised or lowered
    characters into these)."""
    return unicodedata.decomposition(char).startswith(("<super>", "<sub>"))


def document_maths_fonts(fonts: Iterable[str]) -> frozenset[str]:
    """Fonts that count as maths in one document beyond ``is_maths_font``: Computer Modern
    Roman when the body (the most used of ``fonts``, one entry per character) is another
    font, as LaTeX sets maths digits in CMR whatever the text font."""
    counts = Counter(fonts)
    if not counts:
        return frozenset()
    body = counts.most_common(1)[0][0]
    if _TEX_TEXT_FONT.search(body):
        return frozenset()
    return frozenset(f for f in counts if _TEX_TEXT_FONT.search(f))


_SIGNS: Final = frozenset("=+-\u2212<>\u2264\u2265\u2260\u2208\u2192")
_BETWEEN: Final = _SIGNS | frozenset("()[]|/\u00b7\u00d7 ")


def formula_spans(
    texts: Sequence[str],
    fonts: Sequence[str],
    spaces: Sequence[bool],
    extra: Collection[str] = frozenset(),
) -> tuple[tuple[int, int], ...]:
    """The stretches of a line's text that its PDF set in a maths font (task 7.23), as
    ``(start, end)`` indices into the text that ``texts`` make with a space before each
    character whose ``spaces`` is True. ``extra``: more fonts that count as maths here
    (``document_maths_fonts``).

    A stretch covers whole runs of maths characters, the italic letters and the sub- and
    superscripts touching them (LaTeX with Times sets its maths letters in Times Italic), the
    text between two of them with no space ("2" in "x+2x", in a Computer Modern body), and
    the spaces between them, never the spaces around them; a run of only digits and
    punctuation is left out."""
    flags: list[bool] = []
    italic: list[bool] = []
    out: list[str] = []
    for text, font, space in zip(texts, fonts, spaces, strict=True):
        if space:
            flags.append(False)
            italic.append(False)
            out.append(" ")
        maths = (is_maths_font(font) or font in extra) and not _MONOSPACE.search(font)
        flags += [maths] * len(text)
        italic += [bool(_ITALIC_FONT.search(font))] * len(text)
        out.append(text)
    line = "".join(out)
    grown = True
    while grown:  # italic letters and scripts touching maths join it: "f(x)", "x²"
        grown = False
        for i, char in enumerate(line):
            if flags[i] or not (_is_script(char) or (italic[i] and char.isalpha())):
                continue
            touches = (i > 0 and flags[i - 1]) or (i + 1 < len(line) and flags[i + 1])
            if (
                touches
                or any(  # or a letter by itself beside a spaced sign: "y = ax"
                    0 <= sign < len(line)
                    and flags[sign]
                    and line[sign] in _SIGNS
                    and line[(i + sign) // 2] == " "
                    and not line[max(i - 1, 0) : i].isalpha()
                    and not line[i + 1 : i + 2].isalpha()
                    for sign in (i - 2, i + 2)
                )
            ):
                flags[i] = grown = True
    i = 0
    while i < len(line):  # what lies between maths, touching it on both sides: "x+2x"
        end = i
        while end < len(line) and not flags[end] and line[end] != " ":
            end += 1
        if end > i and i > 0 and end < len(line) and flags[i - 1] and flags[end]:
            flags[i:end] = [True] * (end - i)
        i = max(end, i + 1)
    i = 0
    while i < len(line):  # numbers and signs between maths, with spaces: "x² - 2x = (x - 2)"
        end = i
        while end < len(line) and not flags[end] and (line[end] in _BETWEEN or line[end].isdigit()):
            end += 1
        if end > i and i > 0 and end < len(line) and flags[i - 1] and flags[end]:
            flags[i:end] = [True] * (end - i)
        i = max(end, i + 1)
    for i, char in enumerate(line):  # a space between two maths characters is inside
        if char == " " and not flags[i]:
            before = next((flags[j] for j in range(i - 1, -1, -1) if line[j] != " "), False)
            after = next((flags[j] for j in range(i + 1, len(line)) if line[j] != " "), False)
            flags[i] = before and after
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for i, flag in enumerate([*flags, False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            spans.append((start, i))
            start = None
    return tuple((a, b) for a, b in spans if _formula_like(line[a:b]))


def is_prose(line: MathsLine, config: MathsConfig | None = None) -> bool:
    """True if the line reads as text: words in a text font, beyond operator names."""
    config = config or MathsConfig()
    if any(_MONOSPACE.search(c.font) for c in line.chars) or _BULLET.match(line.text):
        return True
    words = letters = 0
    for word in _words(line.chars):
        text = "".join(c.text for c in word)
        if len(word) < 2 or text.lower() in _OPERATORS or any(is_maths_font(c.font) for c in word):
            continue
        words += 1
        letters += len(word)
    return words >= config.prose_words or letters >= config.prose_letters


def _words(chars: Sequence[MathsChar]) -> list[list[MathsChar]]:
    """Runs of letters, split at spaces, at anything that is not a letter, and where a maths
    font starts or ends (TeX sets no spaces, so "values of x one" can come as one run)."""
    words: list[list[MathsChar]] = []
    current: list[MathsChar] = []
    for char in chars:
        breaks = char.space_before or not char.text.isalpha()
        if current and is_maths_font(current[-1].font) != is_maths_font(char.font):
            breaks = True
        if breaks:
            if current:
                words.append(current)
            current = []
        if char.text.isalpha():
            current.append(char)
    if current:
        words.append(current)
    return words


def find_regions(lines: Sequence[MathsLine], config: MathsConfig | None = None) -> list[Region]:
    """The display equations among ``lines``: every upright line of one page (or of one
    column) that is not hidden. A line belongs to one region at most."""
    config = config or MathsConfig()
    prose = [i for i, line in enumerate(lines) if is_prose(line, config)]
    candidates = [
        i
        for i, line in enumerate(lines)
        if line.text.strip()
        and i not in prose
        and _has_maths_or_no_words(line, config)
        and not _continues(lines, i, prose, config)
    ]
    groups = _join(lines, candidates, config)
    regions = []
    for group in groups:
        if len(group) < 2:
            continue
        if not any(is_maths_char(c) for i in group for c in lines[i].chars):
            continue
        if not _stacked(lines, group, config) or _inline(lines, group, config):
            continue
        regions.append(Region(lines=reading_order(lines, group), box=_union(lines, group)))
    return regions


def _has_maths_or_no_words(line: MathsLine, config: MathsConfig) -> bool:
    """A line with a word or two of text ("for x < 0", "by (P5)") is part of an equation only
    when it also holds maths; a short label ("Warning:") is not."""
    if any(is_maths_char(c) for c in line.chars) or _EQUATION_NUMBER.match(line.text.strip()):
        return True
    return not any(
        len(w) >= 2 and "".join(c.text for c in w).lower() not in _OPERATORS
        for w in _words(line.chars)
    )


def _continues(lines: Sequence[MathsLine], i: int, prose: list[int], config: MathsConfig) -> bool:
    """True if line ``i`` is the wrapped end of a sentence: right under a prose line, at line
    spacing, starting at about the same place. A display equation is set off by more space,
    or centred."""
    box = lines[i].box
    for k in prose:
        above = lines[k].box
        em = max(lines[i].size, lines[k].size)
        side, up = _gaps(box, above)
        if (
            side < 0
            and box[1] >= above[1]
            and up <= config.paragraph_gap_em * em
            and abs(box[0] - above[0]) <= config.paragraph_indent_em * em
        ):
            return True
    return False


# --- Joining pieces ----------------------------------------------------------------------


def _gaps(a: Box, b: Box) -> tuple[float, float]:
    """The gap between two boxes sideways and up and down; negative when they overlap."""
    return max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])


def _same_row(a: Box, b: Box) -> bool:
    """True if the boxes overlap up and down by at least half the shorter one."""
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    return overlap >= 0.5 * min(a[3] - a[1], b[3] - b[1])


def _join(
    lines: Sequence[MathsLine], candidates: list[int], config: MathsConfig
) -> list[list[int]]:
    parent = {i: i for i in candidates}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for k, i in enumerate(candidates):
        for j in candidates[k + 1 :]:
            if _linked(lines, i, j, config):
                parent[root(i)] = root(j)
    # Equation numbers join the row they end, from any distance, when nothing is in between.
    for i in candidates:
        if not _EQUATION_NUMBER.match(lines[i].text.strip()):
            continue
        row = [j for j in candidates if j != i and _same_row(lines[i].box, lines[j].box)]
        if row:
            nearest = min(row, key=lambda j: abs(_gaps(lines[i].box, lines[j].box)[0]))
            if not _between(lines, i, nearest):
                parent[root(i)] = root(nearest)
    groups: dict[int, list[int]] = {}
    for i in candidates:
        groups.setdefault(root(i), []).append(i)
    return list(groups.values())


def _linked(lines: Sequence[MathsLine], i: int, j: int, config: MathsConfig) -> bool:
    a, b = lines[i], lines[j]
    em = max(a.size, b.size)
    side, up = _gaps(a.box, b.box)
    return up <= config.join_gap_em * em and side <= config.side_gap_em * em


def _between(lines: Sequence[MathsLine], i: int, j: int) -> bool:
    """True if another line lies on the row between lines ``i`` and ``j``."""
    a, b = lines[i].box, lines[j].box
    left, right = min(a[2], b[2]), max(a[0], b[0])
    return any(
        k not in (i, j)
        and line.box[0] < right
        and line.box[2] > left
        and (_same_row(line.box, a) or _same_row(line.box, b))
        for k, line in enumerate(lines)
    )


# --- Stacking ----------------------------------------------------------------------------


def _stacked(lines: Sequence[MathsLine], group: list[int], config: MathsConfig) -> bool:
    return any(
        _limit(lines[i], lines[j], config) or _fraction(lines, group, i, j, config)
        for i in group
        for j in group
        if i != j
    )


def _centre_y(box: Box) -> float:
    return (box[1] + box[3]) / 2


def _limit(small: MathsLine, big: MathsLine, config: MathsConfig) -> bool:
    """True if ``small`` is a limit or a condition over or under ``big``: smaller, inside it
    sideways, and mostly above or below it."""
    if small.size > config.limit_size_ratio * big.size:
        return False
    s, b = small.box, big.box
    slack = small.size
    inside = s[0] >= b[0] - slack and s[2] <= b[2] + slack
    _, up = _gaps(s, b)
    # Mostly above or below: its middle is a good way off the big piece's middle.
    off = abs(_centre_y(s) - _centre_y(b)) >= 0.3 * (b[3] - b[1])
    return inside and up <= config.join_gap_em * big.size and off


def _centred(a: Box, b: Box, config: MathsConfig) -> bool:
    """True if the boxes overlap sideways and are centred on each other, within
    ``centre_share`` of the wider one plus a point."""
    if _gaps(a, b)[0] >= 0:
        return False
    wider = max(a[2] - a[0], b[2] - b[0])
    return abs((a[0] + a[2]) / 2 - (b[0] + b[2]) / 2) <= config.centre_share * wider + 1.0


def _fraction(
    lines: Sequence[MathsLine], group: list[int], i: int, j: int, config: MathsConfig
) -> bool:
    """True if line ``i`` is over line ``j`` as in a fraction (or the rows of a matrix): one
    above the other, centred on each other, with a piece beside them whose middle is between
    theirs."""
    top, bottom = lines[i].box, lines[j].box
    if _centre_y(top) >= _centre_y(bottom) or _same_row(top, bottom):
        return False
    side, _ = _gaps(top, bottom)
    if side >= 0:
        return False  # not one above the other
    if not _centred(top, bottom, config):
        return False
    both = (min(top[0], bottom[0]), top[1], max(top[2], bottom[2]), bottom[3])
    if any(
        _centred(lines[k].box, top, config)
        and _centre_y(top) < _centre_y(lines[k].box) < _centre_y(bottom)
        for k in group
        if k not in (i, j)
    ):
        return False  # a row like them in between: rows of a table, not a fraction's parts
    em = max(lines[i].size, lines[j].size)
    # Clearly between: a table cell level with one of them is beside it, not between.
    margin = config.between_em * em
    for k in group:
        if k in (i, j):
            continue
        box = lines[k].box
        if _gaps(box, top)[0] < 0 or _gaps(box, bottom)[0] < 0:
            continue  # over or under one of them: not beside
        side_gap, _ = _gaps(box, both)
        reach = config.side_gap_em * max(em, lines[k].size)
        if (
            side_gap <= reach
            and _centre_y(top) + margin < _centre_y(box) < _centre_y(bottom) - margin
            and top[3] >= box[1] - reach
            and bottom[1] <= box[3] + reach
        ):
            return True
    return False


# --- On its own lines --------------------------------------------------------------------


def _inline(lines: Sequence[MathsLine], group: list[int], config: MathsConfig) -> bool:
    """True if a line outside the group (prose) sits on the same row right beside one of its
    pieces: the maths is part of a sentence."""
    members = set(group)
    for k, line in enumerate(lines):
        if k in members:
            continue
        for i in group:
            piece = lines[i]
            overlap = min(line.box[3], piece.box[3]) - max(line.box[1], piece.box[1])
            if overlap < 0.3 * min(line.box[3] - line.box[1], piece.box[3] - piece.box[1]):
                continue
            side, _ = _gaps(line.box, piece.box)
            if side <= config.inline_gap_em * max(line.size, piece.size):
                return True
    return False


# --- Reading order and box ---------------------------------------------------------------


def _union(lines: Sequence[MathsLine], group: Sequence[int]) -> Box:
    boxes = [lines[i].box for i in group]
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def reading_order(lines: Sequence[MathsLine], group: Sequence[int]) -> tuple[int, ...]:
    """The pieces of one equation in reading order: rows top to bottom (pieces overlapping up
    and down are one row, so a fraction is in the row of its "="); in a row, stacks of pieces
    left to right, each stack top to bottom (a numerator, then its denominator)."""
    rows: list[list[int]] = []
    for i in sorted(group, key=lambda i: lines[i].box[1]):
        box = lines[i].box
        for row in rows:
            if any(min(box[3], lines[j].box[3]) - max(box[1], lines[j].box[1]) > 0 for j in row):
                row.append(i)
                break
        else:
            rows.append([i])
    rows = _merge_rows(lines, rows)
    order: list[int] = []
    for row in sorted(rows, key=lambda r: min(lines[i].box[1] for i in r)):
        stacks: list[list[int]] = []
        for i in sorted(row, key=lambda i: lines[i].box[0]):
            box = lines[i].box
            for stack in stacks:
                if any(_gaps(box, lines[j].box)[0] < 0 for j in stack):
                    stack.append(i)
                    break
            else:
                stacks.append([i])
        for stack in stacks:
            order += sorted(stack, key=lambda i: lines[i].box[1])
    return tuple(order)


def _merge_rows(lines: Sequence[MathsLine], rows: list[list[int]]) -> list[list[int]]:
    """Join rows that overlap up and down (a piece found later can bridge two rows)."""
    merged = True
    while merged:
        merged = False
        for a in range(len(rows)):
            for b in range(a + 1, len(rows)):
                if any(
                    min(lines[i].box[3], lines[j].box[3]) - max(lines[i].box[1], lines[j].box[1])
                    > 0
                    for i in rows[a]
                    for j in rows[b]
                ):
                    rows[a] += rows.pop(b)
                    merged = True
                    break
            if merged:
                break
    return rows
