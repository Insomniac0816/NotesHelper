"""Study mode (task 6.17): hidden highlights as fill-in-the-blank questions. Must not
import Qt.

A *blank* is a run of hidden highlighted text in one colour (``core.marks``). With study
mode on, each one is covered by a block of fixed width (``BLANK_WIDTH`` figure spaces, so
its length gives nothing away); the student types an answer and checks it, or reveals it.
The block grows with what is typed in it, never wrapping inside, so the whole answer stays
in sight. An eye at its end (``Piece.PEEK``) shows the answer while the pointer is on it,
and reveals it for good when clicked.

``answer_matches`` is forgiving: case, extra spaces and punctuation at either end do not
count, and on an answer of ``TYPO_MIN_LETTERS`` letters or more one typo (one letter
added, left out or changed) is let through.

``StudySession`` keeps what happened to each blank, for as long as study mode stays on:
nothing of it is ever stored. ``display`` turns a row's text into what study mode draws,
with the map from places in the text to places in what is drawn (search matches and the
blank editor need it).

Two choices are settings (task 6.15): a covered blank is either the fixed width (the
default: its length gives nothing away) or as long as its answer, and the one-typo
tolerance can be turned off.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from notes_helper.core.marks import Format, Mark, formats_per_char, highlight_of
from notes_helper.core.model import NodeType, TreeNode

BLANK_CHAR: Final = "\u2007"  # figure space: as wide as a digit, never breaks a line
BLANK_WIDTH: Final = 10  # characters of BLANK_CHAR in an empty covered blank
PEEK_WIDTH: Final = 2  # characters of BLANK_CHAR at the block's end, for the eye
NO_BREAK: Final = "\u00a0"  # a typed space in the block: the block never wraps inside
TYPO_MIN_LETTERS: Final = 6


@dataclass(frozen=True)
class Blank:
    start: int
    end: int
    colour: Format  # its highlight colour: the block is drawn in it


def blanks(text: str, marks: Iterable[Mark]) -> list[Blank]:
    """The hidden highlights of ``text``, one blank per run of one colour, in order."""
    marks = tuple(marks)
    if not any(m.format == Format.HIDDEN for m in marks):  # a str or a Format
        return []  # most text: nothing hidden, so no blank (task 7.21)
    out: list[Blank] = []
    for i, formats in enumerate(formats_per_char(len(text), marks)):
        colour = highlight_of(formats)
        if Format.HIDDEN not in formats or colour is None:
            continue
        last = out[-1] if out else None
        if last is not None and last.end == i and last.colour is colour:
            out[-1] = Blank(last.start, i + 1, colour)
        else:
            out.append(Blank(i, i + 1, colour))
    return out


def in_blank(spans: Sequence[Blank], start: int, end: int) -> bool:
    """True if ``[start, end)`` shares a character with any of ``spans``."""
    return any(b.start < end and start < b.end for b in spans)


# Matching


def _is_edge(char: str) -> bool:
    return char.isspace() or unicodedata.category(char)[0] in "PS"


def normalise_answer(text: str) -> str:
    """``text`` as answers are compared: lower case, runs of spaces as one, and without
    spaces or punctuation at either end."""
    words = " ".join(text.split()).casefold()
    start, end = 0, len(words)
    while start < end and _is_edge(words[start]):
        start += 1
    while end > start and _is_edge(words[end - 1]):
        end -= 1
    return words[start:end]


def within_one_edit(a: str, b: str) -> bool:
    """True if ``a`` becomes ``b`` with at most one character added, removed or
    changed."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1 :] == b[i + 1 :]
    return a[i:] == b[i + 1 :]


def answer_matches(attempt: str, answer: str, *, typos: bool = True) -> bool:
    """True if ``attempt`` counts as ``answer``. Blank is never right (unless the answer
    is nothing but punctuation). Without ``typos`` one typo is not forgiven."""
    given, wanted = normalise_answer(attempt), normalise_answer(answer)
    if given == wanted:
        return True
    if not given or not typos:
        return False
    letters = sum(1 for c in wanted if c.isalpha())
    return letters >= TYPO_MIN_LETTERS and within_one_edit(given, wanted)


# The session


class Result(StrEnum):
    COVERED = "covered"  # not answered yet: the block shows
    RIGHT = "right"
    WRONG = "wrong"
    REVEALED = "revealed"  # shown without an answer (Esc, a click, Reveal all)


BlankKey = tuple[int, int]  # (node id, start of the blank in its text)


@dataclass(frozen=True)
class BlankState:
    result: Result = Result.COVERED
    typed: str = ""  # what the student typed (kept while covered, the attempt after)

    @property
    def covered(self) -> bool:
        return self.result is Result.COVERED


COVERED: Final = BlankState()


class StudySession:
    """What happened to each blank since study mode was turned on (or reset)."""

    def __init__(self, *, typos: bool = True, answer_length: bool = False) -> None:
        self._states: dict[BlankKey, BlankState] = {}
        # Settings (task 6.15): one typo forgiven on long answers; covered blanks as
        # long as their answers instead of the fixed width.
        self.typos = typos
        self.answer_length = answer_length

    def state(self, key: BlankKey) -> BlankState:
        return self._states.get(key, COVERED)

    def type(self, key: BlankKey, text: str) -> None:
        """The student typed ``text`` into a covered blank (not checked yet)."""
        if self.state(key).covered:
            self._states[key] = BlankState(Result.COVERED, text)

    def check(self, key: BlankKey, attempt: str, answer: str) -> bool:
        """Enter in a covered blank: reveal it, right or wrong. True if right."""
        right = answer_matches(attempt, answer, typos=self.typos)
        self._states[key] = BlankState(Result.RIGHT if right else Result.WRONG, attempt)
        return right

    def reveal(self, key: BlankKey) -> None:
        """Show the answer without answering (a blank answered already stays so)."""
        if self.state(key).covered:
            self._states[key] = BlankState(Result.REVEALED)

    def reveal_all(self, keys: Iterable[BlankKey]) -> None:
        for key in keys:
            self.reveal(key)

    def reset(self) -> None:
        """Cover every blank again and forget every attempt."""
        self._states.clear()

    def correct(self, keys: Iterable[BlankKey]) -> int:
        return sum(1 for key in keys if self.state(key).result is Result.RIGHT)


def note_blanks(forest: Iterable[TreeNode]) -> list[BlankKey]:
    """Every blank of the tree, in reading order. Not a hidden equation's (task 7.24): it
    is covered as a whole and never typed into (``equation_blanks``)."""
    return [
        (item.node.id, blank.start)
        for top in forest
        for item in top.walk()
        if item.node.type is not NodeType.EQUATION
        for blank in blanks(item.node.content, item.node.marks)
    ]


def equation_blanks(forest: Iterable[TreeNode]) -> list[BlankKey]:
    """Every hidden equation of the tree (task 7.24), as ``(node id, 0)``, in reading
    order: covered as a whole, shown by holding its eye or by Reveal all."""
    return [
        (item.node.id, 0)
        for top in forest
        for item in top.walk()
        if item.node.type is NodeType.EQUATION and blanks(item.node.content, item.node.marks)
    ]


def count_text(correct: int, total: int) -> str:
    """The count beside Reset and Reveal all: "7 / 10 correct"."""
    return f"{correct} / {total} correct"


def short_count_text(correct: int, total: int) -> str:
    """``count_text`` when the header is narrow: "7 / 10"."""
    return f"{correct} / {total}"


# What study mode draws


class Piece(StrEnum):
    COVER = "cover"  # the block's typing area: fixed width, or what was typed
    PEEK = "peek"  # the eye at the block's end
    ANSWER = "answer"  # the hidden text, revealed
    ATTEMPT = "attempt"  # a wrong attempt, struck through


@dataclass(frozen=True)
class Span:
    start: int  # in the display text
    end: int
    piece: Piece
    blank: int  # index into the row's blanks
    result: Result
    colour: Format  # the blank's highlight colour


@dataclass(frozen=True)
class Display:
    text: str
    spans: tuple[Span, ...]
    _shift: tuple[tuple[int, int], ...]  # (text index, display offset from it on)

    def place(self, index: int) -> int:
        """A place in the row's text, outside every blank, as a place in ``text``."""
        offset = 0
        for at, shift in self._shift:
            if index < at:
                break
            offset = shift
        return index + offset

    def piece(self, blank: int, piece: Piece) -> Span | None:
        """The ``piece`` of blank ``blank``, if it has one now."""
        return next((s for s in self.spans if s.blank == blank and s.piece is piece), None)

    def cover(self, blank: int) -> Span | None:
        """The typing area of blank ``blank``, if it is covered."""
        return self.piece(blank, Piece.COVER)

    def spoken(self) -> str:
        """``text`` as a screen reader should say it: each covered block as "blank"."""
        out, at = [], 0
        for span in self.spans:
            if span.piece is Piece.COVER:
                out += [self.text[at : span.start], "blank"]
                at = span.end
            elif span.piece is Piece.PEEK:
                at = span.end
        out.append(self.text[at:])
        return "".join(out)


def cover_text(typed: str, width: int = BLANK_WIDTH) -> str:
    """The typing area of a covered block holding ``typed``: what was typed, on one line,
    then figure spaces up to ``width`` (one at least, room for the cursor)."""
    line = NO_BREAK.join(typed.split(" ")).replace("\n", NO_BREAK)
    return line + BLANK_CHAR * max(1, width - len(line))


def blank_width(answer: str, *, answer_length: bool) -> int:
    """How many characters wide an empty covered blank is: the fixed width, or (the
    Blank length setting, task 6.15) as long as its answer."""
    return max(1, len(answer)) if answer_length else BLANK_WIDTH


def display(
    text: str,
    spans: Sequence[Blank],
    states: Sequence[BlankState],
    *,
    answer_length: bool = False,
) -> Display:
    """``text`` as study mode draws it, each blank as its ``states`` entry says: covered,
    a fixed-width block (with ``answer_length``, as long as the answer); right or
    revealed, the answer; wrong, the struck-through attempt
    and then the answer."""
    out: list[str] = []
    pieces: list[Span] = []
    shift: list[tuple[int, int]] = []
    at = 0  # in text
    size = 0  # of the display so far

    def put(part: str, piece: Piece | None = None, blank: int = 0) -> None:
        nonlocal size
        if piece is not None and part:
            b, result = spans[blank], states[blank].result
            pieces.append(Span(size, size + len(part), piece, blank, result, b.colour))
        out.append(part)
        size += len(part)

    for index, (blank, state) in enumerate(zip(spans, states, strict=True)):
        put(text[at : blank.start])
        answer = text[blank.start : blank.end]
        if state.covered:
            width = blank_width(answer, answer_length=answer_length)
            put(cover_text(state.typed, width), Piece.COVER, index)
            put(BLANK_CHAR * PEEK_WIDTH, Piece.PEEK, index)
        else:
            attempt = " ".join(state.typed.split())
            if state.result is Result.WRONG and attempt:
                put(attempt, Piece.ATTEMPT, index)
                put(" ")
            put(answer, Piece.ANSWER, index)
        at = blank.end
        shift.append((at, size - at))
    put(text[at:])
    return Display("".join(out), tuple(pieces), tuple(shift))
