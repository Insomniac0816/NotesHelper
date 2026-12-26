"""Search in every note (task 8.23): what a result holds, and what to mark in it. Must not
import Qt.

``Repository.search_notes`` finds the rows through the full-text index: a row matches if it
holds every word of the query, in any order, as a word or the start of one, ignoring case
and accents. ``mark`` finds those words again in the row's text, to draw them marked, and
picks what goes in the note's find box when the row is opened. That box looks for exact
text (``core.search``), so it gets the text as the row writes it: the whole query where the
row holds it in one piece, else its longest word.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Final

from notes_helper.core.model import NodeType

MIN_QUERY: Final = 2  # characters: one letter starts too many words to be of use
RESULT_LIMIT: Final = 50  # rows listed in all
PER_NOTE: Final = 5  # rows listed for one note, so a long note leaves room for the others
SHORT_WORDS: Final = 3  # a row of no more says too little alone: its heading shows (task 9.3)
SHORT_CHARACTERS: Final = 12  # the same for Chinese and Japanese, written without spaces

_WORD: Final = re.compile(r"[^\W_]+")
_GAP: Final = r"(?:(?!\n)[\W_])+"  # between two words, on one line: the find box holds one
_NO_SPACES: Final = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


@dataclass(frozen=True)
class FoundRow:
    node_id: int
    type: NodeType
    text: str  # as shown: a table's cell text, never its JSON
    source_page: int | None
    heading: str = ""  # for a very short row: the heading above it, if there is one


@dataclass(frozen=True)
class FoundNote:
    """One note's matching rows, best first."""

    note_id: int
    title: str
    notebook_id: int
    notebook: str
    rows: tuple[FoundRow, ...]
    count: int  # every matching row of the note, listed or not
    next_row: FoundRow | None = None  # the best one not listed, if any
    board: bool = False  # a concept map board: its own cards (task 8.11)

    @property
    def more(self) -> int:
        return self.count - len(self.rows)


@dataclass(frozen=True)
class FoundNotes:
    """The notes with a match, the one with the best match first."""

    notes: tuple[FoundNote, ...] = ()
    total: int = 0  # every matching row, listed or not
    note_total: int = 0  # every note with a match, listed or not

    @property
    def shown(self) -> int:
        return sum(len(note.rows) for note in self.notes)


@dataclass(frozen=True)
class Marked:
    spans: tuple[tuple[int, int], ...] = ()  # (start, length) in the text, in order
    find: str = ""  # for the note's find box; empty if nothing could be marked


def searchable(query: str) -> bool:
    """True if ``query`` is long enough to look for in the notes."""
    return len(query.strip()) >= MIN_QUERY


def very_short(text: str) -> bool:
    """True if a row says so little that a result needs the heading above it too."""
    if _NO_SPACES.search(text):
        return sum(not char.isspace() for char in text) <= SHORT_CHARACTERS
    return len(text.split()) <= SHORT_WORDS


def says_more(heading: str, text: str) -> bool:
    """True if ``heading`` has something to add to ``text``: not blank, nor the same."""
    words = heading.casefold().split()
    return bool(words) and words != text.casefold().split()


def found_label(found: FoundNotes) -> str:
    """ "6 rows in 3 notes", or "50 of 160" when not every row is listed."""
    if found.shown < found.total:
        return f"{found.shown:,} of {found.total:,}"
    rows = "1 row" if found.total == 1 else f"{found.total:,} rows"
    notes = "1 note" if found.note_total == 1 else f"{found.note_total:,} notes"
    return f"{rows} in {notes}"


def _fold(text: str) -> tuple[str, list[int]]:
    """``text`` in lower case without its accents, as the index sees it, and the place in
    ``text`` of each character of the result."""
    if text.isascii():
        return text.lower(), list(range(len(text)))
    folded: list[str] = []
    places: list[int] = []
    for place, char in enumerate(text):
        for part in unicodedata.normalize("NFD", char):
            if not unicodedata.combining(part):
                low = part.lower()
                folded.append(low)
                places.extend([place] * len(low))
    return "".join(folded), places


def _find(words: list[str], folded: str, places: list[int], text: str) -> list[tuple[int, int]]:
    """``(start, end)`` in ``text`` of ``words`` one after another, from the start of a
    word."""
    pattern = r"(?<![^\W_])" + _GAP.join(re.escape(word) for word in words)
    spans = []
    for match in re.finditer(pattern, folded):
        end = places[match.end() - 1] + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1  # an accent written as a character of its own
        spans.append((places[match.start()], end))
    return spans


def mark(text: str, query: str) -> Marked:
    """Where ``text`` holds ``query``, and what to look for in the note."""
    terms = [words for term in query.split() if (words := _WORD.findall(_fold(term)[0]))]
    if not terms:
        return Marked()
    folded, places = _fold(text)
    whole = _find([word for words in terms for word in words], folded, places, text)
    if whole:
        start, end = whole[0]
        return Marked(tuple((a, b - a) for a, b in whole), text[start:end])
    find, longest = "", 0
    spans: list[tuple[int, int]] = []
    for words in terms:
        found = _find(words, folded, places, text)
        spans += found
        if found and found[0][1] - found[0][0] > longest:
            start, end = found[0]
            find, longest = text[start:end], end - start
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return Marked(tuple((start, end - start) for start, end in merged), find)
