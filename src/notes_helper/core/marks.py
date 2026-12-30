"""Inline formatting inside a node's text (task 6.4). Must not import Qt.

A node's ``content`` is always plain text, exactly what the student reads. Bold, italic,
code and formulas are kept beside it as *marks*: spans ``[start, end)`` counted in
characters of ``content`` (Python string indices), each with one format. So the full-text
index, search spans, splitting and joining all work on plain text, and the markup can
never be matched by a search.

Stored in ``nodes.marks`` (and in drafts and versions) as a JSON list of
``[start, end, format]``, for example ``[[0, 4, "bold"], [6, 9, "math"]]``; ``[]`` for
plain text.

Marks are kept normalised (``normalise``): inside the text, never empty, spans of the same
format neither overlapping nor touching, sorted by start, then end, then format. Code and
formula never overlap: a formula is not code. Bold and italic combine with anything.

Highlights (task 6.16) are marks too, one format per colour (``highlight_yellow``...): the
colour is a key, its look a theme token of the same name. A character has at most one
highlight colour; a new one replaces the old. They combine with every other format.

A highlight can be hidden for study mode (task 6.17): a ``hidden`` mark over the same
characters. It only ever sits on highlighted text (``from_formats`` drops it elsewhere),
so taking the highlight away takes the hiding with it; changing the colour keeps it.

A link to a heading, chapter or block (task 9.9, ``core.links``) is a mark too, with a ``Link``
in place of a ``Format``: the id of the row it leads to, stored as a fourth item,
``[4, 12, "link", 57]``. The text under it is that row's title. A link is one piece: cut in
two, or changed inside, its text stays as plain text. A character is in one link at most.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Format(StrEnum):
    BOLD = "bold"
    ITALIC = "italic"
    CODE = "code"
    MATH = "math"
    HIGHLIGHT_YELLOW = "highlight_yellow"
    HIGHLIGHT_GREEN = "highlight_green"
    HIGHLIGHT_BLUE = "highlight_blue"
    HIGHLIGHT_PINK = "highlight_pink"
    HIGHLIGHT_ORANGE = "highlight_orange"
    HIDDEN = "hidden"


@dataclass(frozen=True)
class Link:
    """The text leads to the row ``target``."""

    target: int  # a node id, of any note; the row may be gone

    @property
    def value(self) -> str:
        """Its name in the stored JSON, as a ``Format`` has."""
        return "link"


Kind = Format | Link


HIGHLIGHTS: Final = (
    Format.HIGHLIGHT_YELLOW,
    Format.HIGHLIGHT_GREEN,
    Format.HIGHLIGHT_BLUE,
    Format.HIGHLIGHT_PINK,
    Format.HIGHLIGHT_ORANGE,
)
ORDER: Final = (
    Format.BOLD,
    Format.ITALIC,
    Format.CODE,
    Format.MATH,
    *HIGHLIGHTS,
    Format.HIDDEN,
)
_RANK: Final = {f: i for i, f in enumerate(ORDER)}
# Formats that cannot share a character: applying one takes the others away.
_EXCLUSIVE: Final[dict[Format, frozenset[Format]]] = {
    Format.CODE: frozenset({Format.MATH}),
    Format.MATH: frozenset({Format.CODE}),
    **{h: frozenset(HIGHLIGHTS) - {h} for h in HIGHLIGHTS},
}


@dataclass(frozen=True)
class Mark:
    start: int
    end: int
    format: Kind


Marks = tuple[Mark, ...]
FormatSet = frozenset[Kind]
PLAIN: Final[FormatSet] = frozenset()


def _sort_key(mark: Mark) -> tuple[int, int, int, int]:
    if isinstance(mark.format, Link):
        return (mark.start, mark.end, len(ORDER), mark.format.target)
    return (mark.start, mark.end, _RANK[mark.format], 0)


def _kind(kind: Kind) -> Kind:
    return kind if isinstance(kind, Link) else Format(kind)


def link_of(formats: FormatSet) -> Link | None:
    """The link among ``formats``, or None."""
    return next((f for f in formats if isinstance(f, Link)), None)


def link_marks(marks: Iterable[Mark]) -> list[tuple[int, int, int]]:
    """The links among ``marks``, in order: (start, end, target)."""
    return [(m.start, m.end, m.format.target) for m in marks if isinstance(m.format, Link)]


def without_links(marks: Iterable[Mark]) -> Marks:
    """``marks`` with every link plain text."""
    return tuple(m for m in marks if not isinstance(m.format, Link))


def formats_per_char(length: int, marks: Iterable[Mark]) -> list[FormatSet]:
    """The formats of each of ``length`` characters."""
    sets: list[set[Kind]] = [set() for _ in range(length)]
    for mark in marks:
        for i in range(max(mark.start, 0), min(mark.end, length)):
            sets[i].add(_kind(mark.format))
    return [frozenset(s) for s in sets]


def from_formats(sets: Sequence[FormatSet]) -> Marks:
    """Marks from the formats of each character: one mark per run of a format. Hidden
    is dropped where there is no highlight."""
    sets = [
        s - {Format.HIDDEN} if Format.HIDDEN in s and highlight_of(s) is None else s for s in sets
    ]
    marks: list[Mark] = []
    present = frozenset[Kind]().union(*sets)  # most text has one format, or none (task 9.17)
    for fmt in present:
        start: int | None = None
        for i, formats in enumerate([*sets, PLAIN]):
            if fmt in formats and start is None:
                start = i
            elif fmt not in formats and start is not None:
                marks.append(Mark(start, i, fmt))
                start = None
    return tuple(sorted(marks, key=_sort_key))


def normalise(marks: Iterable[Mark], length: int) -> Marks:
    """``marks`` kept inside a text of ``length`` characters, merged and sorted. Where
    code and formula overlap, the formula wins (it is the more specific)."""
    marks = tuple(marks)
    if not marks:
        return ()
    sets = formats_per_char(length, marks)
    for i, formats in enumerate(sets):
        if Format.CODE in formats and Format.MATH in formats:
            formats = formats - {Format.CODE}
        colours = [h for h in HIGHLIGHTS if h in formats]
        if len(colours) > 1:  # the last colour in ``HIGHLIGHTS`` wins: any rule will do
            formats = formats - set(colours[:-1])
        links = [f for f in formats if isinstance(f, Link)]
        if len(links) > 1:
            formats = formats - set(sorted(links, key=lambda link: link.target)[1:])
        sets[i] = formats
    return from_formats(sets)


def with_format(formats: FormatSet, fmt: Format) -> FormatSet:
    """``formats`` plus ``fmt``, less the format it cannot share a character with."""
    return (formats - _EXCLUSIVE.get(fmt, frozenset())) | {fmt}


def covers(marks: Iterable[Mark], start: int, end: int, fmt: Format) -> bool:
    """True if every character in ``[start, end)`` has ``fmt`` (False for an empty range)."""
    if end <= start:
        return False
    return all(fmt in s for s in formats_per_char(end, marks)[start:end])


def toggle(marks: Iterable[Mark], length: int, start: int, end: int, fmt: Format) -> Marks:
    """Toolbar or key on ``[start, end)``: take ``fmt`` away if all of the range has it,
    else give it to all of the range (taking away code from a formula, or the reverse)."""
    marks = tuple(marks)
    start, end = max(start, 0), min(end, length)
    if end <= start:
        return normalise(marks, length)
    remove = covers(marks, start, end, fmt)
    sets = formats_per_char(length, marks)
    for i in range(start, end):
        if remove:
            sets[i] = sets[i] - {fmt}
        else:
            sets[i] = with_format(sets[i], fmt)
    return from_formats(sets)


def highlight_of(formats: FormatSet) -> Format | None:
    """The highlight colour among ``formats``, or None."""
    return next((h for h in HIGHLIGHTS if h in formats), None)


def highlighted(marks: Iterable[Mark], start: int, end: int) -> bool:
    """True if every character in ``[start, end)`` has a highlight, whatever its colour
    (False for an empty range)."""
    if end <= start:
        return False
    sets = formats_per_char(end, marks)[start:end]
    return all(highlight_of(s) is not None for s in sets)


def set_highlight(
    marks: Iterable[Mark], length: int, start: int, end: int, colour: Format | None
) -> Marks:
    """``[start, end)`` highlighted in ``colour`` (a ``HIGHLIGHTS`` format), replacing any
    other colour there; None takes every highlight away from it."""
    marks = tuple(marks)
    start, end = max(start, 0), min(end, length)
    sets = formats_per_char(length, marks)
    for i in range(start, end):
        plain = sets[i] - set(HIGHLIGHTS)
        sets[i] = plain | {colour} if colour is not None else plain
    return from_formats(sets)


def whole_highlight(marks: Iterable[Mark], length: int) -> Marks:
    """Only the highlight of ``marks``, over all ``length`` characters (an equation, task
    7.24, is highlighted as a whole or not at all): the colour of the first highlighted
    character, hidden if any hidden highlight is there. () if nothing is highlighted."""
    marks = tuple(marks)
    colour = next((Format(m.format) for m in marks if m.format in HIGHLIGHTS), None)
    if colour is None or length <= 0:
        return ()
    out = [Mark(0, length, colour)]
    if any(m.format == Format.HIDDEN for m in marks):
        out.append(Mark(0, length, Format.HIDDEN))
    return tuple(sorted(out, key=_sort_key))


def toggle_highlight(
    marks: Iterable[Mark], length: int, start: int, end: int, colour: Format
) -> Marks:
    """Ctrl/Cmd+Shift+H on ``[start, end)``: take the highlight away if all of the range has
    one (any colour), else highlight all of it in ``colour``."""
    marks = tuple(marks)
    on = not highlighted(marks, max(start, 0), min(end, length))
    return set_highlight(marks, length, start, end, colour if on else None)


def highlight_spans(marks: Iterable[Mark], length: int) -> list[tuple[int, int, Format]]:
    """Each run of one highlight colour: ``(start, end, colour)``, in order."""
    out: list[tuple[int, int, Format]] = []
    for i, formats in enumerate(formats_per_char(length, marks)):
        colour = highlight_of(formats)
        if colour is None:
            continue
        if out and out[-1][1] == i and out[-1][2] is colour:
            out[-1] = (out[-1][0], i + 1, colour)
        else:
            out.append((i, i + 1, colour))
    return out


def hide_targets(marks: Iterable[Mark], length: int, start: int, end: int) -> list[tuple[int, int]]:
    """The highlights the eye toggle acts on (task 6.17): each one-colour highlight run
    that ``[start, end)`` touches; with no selection (``start == end``), the run the
    cursor is in, or the one just before it."""
    spans = highlight_spans(marks, length)
    if end > start:
        return [(s, e) for s, e, _ in spans if s < end and e > start]
    inside = [(s, e) for s, e, _ in spans if s <= start < e]
    if inside:
        return inside
    return [(s, e) for s, e, _ in spans if s < start <= e][:1]


def hidden_state(marks: Iterable[Mark], length: int, start: int, end: int) -> bool | None:
    """True if every highlight the eye toggle acts on is hidden, False if one is shown,
    None if it acts on none (no highlight there)."""
    marks = tuple(marks)
    targets = hide_targets(marks, length, start, end)
    if not targets:
        return None
    sets = formats_per_char(length, marks)
    return all(Format.HIDDEN in sets[i] for s, e in targets for i in range(s, e))


def toggle_hidden(marks: Iterable[Mark], length: int, start: int, end: int) -> Marks:
    """The eye toggle on ``[start, end)``: show the highlights it acts on if all are
    hidden, else hide them all. Unchanged (normalised) if there are none."""
    marks = tuple(marks)
    state = hidden_state(marks, length, start, end)
    sets = formats_per_char(length, marks)
    if state is not None:
        for s, e in hide_targets(marks, length, start, end):
            for i in range(s, e):
                sets[i] = sets[i] - {Format.HIDDEN} if state else sets[i] | {Format.HIDDEN}
    return from_formats(sets)


def set_format(marks: Iterable[Mark], length: int, fmt: Format, *, on: bool) -> Marks:
    """``fmt`` on (or off) over the whole text."""
    sets = formats_per_char(length, marks)
    for i, formats in enumerate(sets):
        sets[i] = with_format(formats, fmt) if on else formats - {fmt}
    return from_formats(sets)


def cut(marks: Iterable[Mark], start: int, end: int) -> Marks:
    """The marks of the text ``[start, end)``, counted from ``start``. A link that is only
    partly in it is none."""
    out = [
        Mark(max(m.start, start) - start, min(m.end, end) - start, m.format)
        for m in marks
        if m.end > start
        and m.start < end
        and not (isinstance(m.format, Link) and (m.start < start or m.end > end))
    ]
    return tuple(sorted((m for m in out if m.end > m.start), key=_sort_key))


def join(first: Iterable[Mark], length: int, second: Iterable[Mark], second_length: int) -> Marks:
    """The marks of two texts put together: ``second`` starts after ``length`` characters."""
    moved = (Mark(m.start + length, m.end + length, m.format) for m in second)
    return normalise((*first, *moved), length + second_length)


def adjust(marks: Iterable[Mark], old: str, new: str) -> Marks:
    """Marks of ``old`` moved along with an edit that turned it into ``new``: the edit is
    taken as one replaced stretch between the common start and end. A mark around the
    whole stretch covers what replaced it; text typed just before or after a mark stays
    outside it; a mark partly inside the stretch loses that part, and a link changed inside
    is none any more."""
    marks = tuple(marks)
    if old == new or not marks:
        return normalise(marks, len(new))
    size = min(len(old), len(new))
    head = 0
    while head < size and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < size - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    old_end, new_end = len(old) - tail, len(new) - tail

    def start(pos: int) -> int:
        if pos < head:
            return pos
        return pos - old_end + new_end if pos >= old_end else new_end

    def end(pos: int) -> int:
        if pos <= head:
            return pos
        return pos - old_end + new_end if pos >= old_end else head

    moved = (
        Mark(start(m.start), end(m.end), m.format)
        for m in marks
        if not (isinstance(m.format, Link) and head < m.end and old_end > m.start)
    )
    return normalise(moved, len(new))


def runs(text: str, marks: Iterable[Mark]) -> list[tuple[str, FormatSet]]:
    """``text`` cut into runs of characters with the same formats, in order."""
    marks = tuple(marks)
    if not marks:  # most text: one plain run (task 7.21)
        return [(text, PLAIN)] if text else []
    out: list[tuple[str, FormatSet]] = []
    for char, formats in zip(text, formats_per_char(len(text), marks), strict=True):
        if out and out[-1][1] == formats:
            out[-1] = (out[-1][0] + char, formats)
        else:
            out.append((char, formats))
    return out


# Storage


def to_json(marks: Iterable[Mark]) -> str:
    return json.dumps([_to_item(m) for m in marks], separators=(",", ":"))


def _to_item(mark: Mark) -> list[int | str]:
    if isinstance(mark.format, Link):
        return [mark.start, mark.end, mark.format.value, mark.format.target]
    return [mark.start, mark.end, mark.format.value]


def from_json(text: str | None) -> Marks:
    """Marks from their stored JSON ("" or None: none). Raises ``ValueError`` if bad."""
    if not text:
        return ()
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError(f"marks must be a JSON list, got {text!r}")
    marks = []
    for item in data:
        if (
            not isinstance(item, list)
            or len(item) != (4 if item[2:3] == ["link"] else 3)
            or not all(isinstance(n, int) and not isinstance(n, bool) for n in item[:2] + item[3:])
        ):
            raise ValueError(f"a mark must be [start, end, format], got {item!r}")
        kind = Link(item[3]) if len(item) == 4 else Format(item[2])
        marks.append(Mark(item[0], item[1], kind))
    return tuple(sorted(marks, key=_sort_key))
