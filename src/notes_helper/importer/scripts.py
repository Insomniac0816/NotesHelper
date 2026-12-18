"""Subscripts and superscripts: find them in a line of characters and turn them into Unicode,
so "H₂O", "SO₄²⁻" and "x²" stay plain, searchable text. Must not import Qt.

A script belongs to a base: the character of main text before it. It is both smaller than
that base and raised or lowered from its baseline: size alone would catch a footnote marker or
a smaller word, and a shift alone a large symbol or a letter in another font. Measuring from
the base, not from the whole line, keeps "CO₃²⁻" right (more script than main text) and a
square on the bottom of a fraction ("2²", lower than the line). The first character of a line
has no base, so a raised marker there is not a superscript. A character far larger than the
line's usual text, or far off its baseline (a display ∑ or ∫), is not a base either: its
limits are task 7.3's. Nor is a radical sign, whose glyph hangs above the number under it:
that number is not a script.

A script is a few characters on its base: a run with a word space inside it is text set
apart from a symbol before it (a "✗" bullet drawn on another baseline), not a script.

A run of scripts is converted only when every character in it has a Unicode form (digits,
plus, minus, brackets and, raised, n); otherwise it stays as normal text in place, since
"e²x" would read as e² times x where "e2x" at least looks flat.

Scripts stacked one above the other (a sub- and a superscript on one base, "a²₀") start at the
same place, right after their base, and the lower one drops no further than a subscript. A
fraction or a limit is stacked too, but is centred, set apart or deeper, and its parts can
land on two lines: those are left as they are (task 7.3).

Coordinates are along the line (``left``, ``right``) and across it (``baseline``, growing
downwards as on the page), so the same rules work for turned text.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

_SUPER: Final = dict(zip("0123456789+-\u2212\u2013()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁻⁽⁾ⁿ", strict=True))
_SUB: Final = dict(zip("0123456789+-\u2212\u2013()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₋₍₎", strict=True))
_RADICALS: Final = frozenset("√∛∜")


@dataclass(frozen=True)
class ScriptConfig:
    """Thresholds. Those ending in ``_em`` are multiples of the base's size."""

    # A script is at most this share of its base's size.
    size_ratio: float = 0.85
    # Its baseline is shifted from the base's by at least this, and at most this.
    min_shift_em: float = 0.08
    max_shift_em: float = 0.7
    # A character more than this many times the line's usual size, or further than
    # ``max_shift_em`` of it from the line's usual baseline, is not a base.
    max_base_ratio: float = 1.6
    # The usual size is the largest one at least this share of the line's characters are
    # set in (its main text, even where scripts outnumber it).
    usual_share: float = 0.3
    # Stacked scripts start within this of each other ...
    stack_align_em: float = 0.2
    # ... and a script starts within this of the end of its base.
    base_gap_em: float = 0.2
    # The lower of two stacked scripts drops at most this below the base. A fraction's
    # denominator drops further (about 0.34 em in TeX, against 0.25 for a subscript).
    max_stack_drop_em: float = 0.3


@dataclass(frozen=True)
class Glyph:
    """One character of a line, in the line's own coordinates."""

    text: str
    left: float
    right: float
    baseline: float  # grows downwards: a raised character has a smaller baseline
    size: float
    space_before: bool = False  # a word space comes before it


@dataclass(frozen=True)
class _Usual:
    """The size a line's main text is set in, and where those characters sit."""

    size: float
    baseline: float


def _usual(line: Sequence[Glyph], config: ScriptConfig) -> _Usual:
    counts = Counter(g.size for g in line)
    common = [s for s, n in counts.items() if n >= config.usual_share * len(line)]
    size = max(common) if common else counts.most_common(1)[0][0]
    return _Usual(size, statistics.median(g.baseline for g in line if g.size == size))


def _can_be_base(glyph: Glyph, usual: _Usual, config: ScriptConfig) -> bool:
    return (
        glyph.text not in _RADICALS
        and glyph.size <= config.max_base_ratio * usual.size
        and abs(glyph.baseline - usual.baseline) <= config.max_shift_em * usual.size
    )


def _shift(glyph: Glyph, base: Glyph | None, config: ScriptConfig) -> int:
    """+1 if ``glyph`` is a superscript of ``base``, -1 if a subscript, 0 if neither."""
    if base is None or base.size <= 0 or glyph.size > config.size_ratio * base.size:
        return 0
    moved = (base.baseline - glyph.baseline) / base.size
    if not config.min_shift_em <= abs(moved) <= config.max_shift_em:
        return 0
    return 1 if moved > 0 else -1


def _marks(
    glyphs: Sequence[Glyph],
    usual: _Usual,
    config: ScriptConfig,
    base: Glyph | None = None,
    plain: frozenset[int] = frozenset(),
) -> tuple[list[int], list[Glyph | None]]:
    """``_shift`` of each glyph against the base before it (``base`` for the first), and
    that base. A glyph that is not a script is the next base, if it can be one. Glyphs at
    the indexes in ``plain`` are taken as not scripts."""
    marks: list[int] = []
    bases: list[Glyph | None] = []
    for i, g in enumerate(glyphs):
        under_radical = i > 0 and glyphs[i - 1].text in _RADICALS
        mark = 0 if i in plain or under_radical else _shift(g, base, config)
        marks.append(mark)
        bases.append(base)
        if not mark:
            base = g if _can_be_base(g, usual, config) else None
    return marks, bases


def _overlap(a: Glyph, b: Glyph) -> bool:
    """True if one is above the other: they share over 30% of the narrower's width."""
    narrower = min(a.right - a.left, b.right - b.left)
    return min(a.right, b.right) - max(a.left, b.left) > 0.3 * max(narrower, 0.0)


def _stack_of_scripts(a: Glyph, b: Glyph, base: Glyph, config: ScriptConfig) -> bool:
    """True if ``a`` and ``b``, one above the other, are a super- and a subscript on
    ``base``: they start together, right after it, and the lower drops no further than a
    subscript does. Otherwise (centred, set apart or deeper) they are a fraction or a
    limit."""
    em = base.size
    start = min(a.left, b.left)
    return (
        abs(a.left - b.left) <= config.stack_align_em * em
        and abs(start - base.right) <= config.base_gap_em * em
        and max(a.baseline, b.baseline) - base.baseline <= config.max_stack_drop_em * em
    )


def _in_fraction(
    glyph: Glyph, mark: int, base: Glyph, others: Sequence[Glyph], config: ScriptConfig
) -> bool:
    """True if a character of another line is right above or below ``glyph``, shifted the
    other way from the same base: the two are a fraction split over two lines."""
    return any(_overlap(g, glyph) and _shift(g, base, config) == -mark for g in others)


def find(
    line: Sequence[Glyph], others: Sequence[Glyph] = (), config: ScriptConfig | None = None
) -> list[int]:
    """For each glyph of ``line``, in order: +1 if it is a superscript, -1 if a subscript,
    0 if neither. Whether it has a Unicode form is left to ``render``.

    ``others`` are characters of the page's other lines, to tell a fraction split over two
    lines (see ``_in_fraction``).
    """
    config = config or ScriptConfig()
    if not line:
        return []
    usual = _usual(line, config)
    plain: set[int] = set()
    # A run found not to be scripts (part of a fraction) starts with main text, which is
    # the base of what follows it ("P₂V₂" over a fraction bar after "="): take its first
    # character as main text and measure again, until nothing more is turned down.
    while True:
        marks, bases = _marks(line, usual, config, plain=frozenset(plain))
        rejected = [
            run
            for run in _runs(marks)
            if not _is_script_run(line, marks, bases, run, others, config)
        ]
        if not rejected:
            return marks
        plain.update(run.start for run in rejected)


def _runs(marks: Sequence[int]) -> list[range]:
    """Stretches of consecutive marks that are all +1 or all -1."""
    runs: list[range] = []
    i = 0
    while i < len(marks):
        j = i + 1
        while marks[i] and j < len(marks) and marks[j] == marks[i]:
            j += 1
        if marks[i]:
            runs.append(range(i, j))
        i = j
    return runs


def _is_script_run(
    line: Sequence[Glyph],
    marks: Sequence[int],
    bases: Sequence[Glyph | None],
    run: range,
    others: Sequence[Glyph],
    config: ScriptConfig,
) -> bool:
    if any(line[k].space_before for k in run[1:]):
        return False  # words, not a script
    for k in run:
        glyph, base = line[k], bases[k]
        if base is None:  # cannot happen: a marked glyph has a base
            return False
        if _in_fraction(glyph, marks[k], base, others, config):
            return False
        for m, partner in enumerate(line):
            if (
                marks[m] == -marks[k]
                and _overlap(partner, glyph)
                and not _stack_of_scripts(glyph, partner, base, config)
            ):
                return False  # a fraction or a limit
    return True


def attach_point(
    line: Sequence[Glyph],
    stray: Sequence[Glyph],
    others: Sequence[Glyph] = (),
    config: ScriptConfig | None = None,
) -> int | None:
    """Where ``stray``, a piece split off from ``line``, goes back into it if it starts with
    that line's sub- or superscripts: the index of the glyph it goes before. None if it
    does not.

    That happens to a script stacked under or over another one (the two do not overlap
    enough to be read as one line), sometimes with the rest of the line after it, and to
    scripts drawn out of order. The piece's first characters must be scripts of the line's
    character before them, starting right after it or after its scripts, or be stacked on a
    script of the line as scripts are (not as a fraction is). They must not sit above or
    below the line's main text. Anything after them must be the line going on (main text on
    the base's baseline, with scripts of its own), and then the piece goes at the end of the
    line.
    ``others`` are characters of the page's other pieces, as in ``find``.
    """
    config = config or ScriptConfig()
    if not line or not stray:
        return None
    usual = _usual(line, config)
    line_marks = find(line, others, config)
    first = stray[0]
    before = [
        g for g, mark in zip(line, line_marks, strict=True) if not mark and g.left <= first.left
    ]
    if not before:
        return None
    base = max(before, key=lambda g: g.left)
    if not _can_be_base(base, usual, config):
        return None
    marks, _ = _marks(stray, usual, config, base)
    lead = next((k for k, mark in enumerate(marks) if not mark), len(marks))
    if not lead or any(g.space_before for g in stray[1:lead]):
        return None
    slack = config.min_shift_em * base.size
    if any(
        not mark and abs(g.baseline - base.baseline) > slack
        for g, mark in zip(stray, marks, strict=True)
    ):
        return None  # not the line going on
    for glyph, mark in zip(stray[:lead], marks, strict=False):
        if _in_fraction(glyph, mark, base, others, config):
            return None
    for g, mark in zip(line, line_marks, strict=True):
        if any(_overlap(g, s) for s in stray[:lead]) and mark != -marks[0]:
            return None  # over or under the main text, or a script shifted the same way
    partners = [
        g
        for g, mark in zip(line, line_marks, strict=True)
        if mark == -marks[0] and _overlap(g, first)
    ]
    if partners:
        if not all(_stack_of_scripts(first, p, base, config) for p in partners):
            return None
    else:
        # It starts right after the base, or after a script of the base before it.
        ends = [g.right for g in line[line.index(base) :] if g.right <= first.left + slack]
        if not ends or first.left - max(ends) > config.base_gap_em * base.size:
            return None
    at = sum(1 for g in line if g.left <= first.left + config.stack_align_em * base.size)
    return at if lead == len(stray) or at == len(line) else None


def render(texts: Sequence[str], marks: Sequence[int]) -> list[str]:
    """``texts`` with each run of marked characters turned into Unicode super- (+1) or
    subscripts (-1), when every character in the run has a form; otherwise the run stays
    as it is."""
    result = list(texts)
    for run in _runs(marks):
        table = _SUPER if marks[run.start] > 0 else _SUB
        if all(texts[k] in table for k in run):
            for k in run:
                result[k] = table[texts[k]]
    return result
