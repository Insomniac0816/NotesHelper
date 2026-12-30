"""Find text in the open note (task 3.3). Must not import Qt.

Search reads the node tree in memory, not the database, so it sees what is on the page,
including edits not saved yet. Every node's text is searched; for an image that is its
caption, never its file path; for a table (task 6.9), its cell text
(``core.table.Table.cell_text``), never its JSON, so a match's start indexes that text.
An equation (task 7.24) is found by its LaTeX source, and by the symbols its
names stand for (sigma's symbol finds ``\\sigma``; ``core.equation.find_in_source``).
Matching ignores case, and matches do not overlap. In study mode (task 6.17) a match that
touches hidden highlighted text is left out, so search cannot give an answer away.

Matches come in reading order: the order of the nodes in the tree, then left to right in a
node. That is the order Enter (next) and Shift+Enter (previous) step through.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from notes_helper.core.equation import find_in_source
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.study import blanks, in_blank
from notes_helper.core.table import node_text


@dataclass(frozen=True)
class Match:
    node_id: int
    start: int  # index into the node's text (``node_text``)
    length: int

    @property
    def end(self) -> int:
        return self.start + self.length


def normalise_query(text: str) -> str:
    """The query as searched: without spaces at either end. Blank means no search."""
    return text.strip()


def fold(text: str) -> str:
    """``text`` in lower case, one character for one, so an index into the result is an
    index into ``text``. A character whose lower case is longer (such as "İ") is kept."""
    if text.isascii():  # most notes, and many times faster in a long one (task 9.17)
        return text.lower()
    return "".join(c if len(low := c.lower()) != 1 else low for c in text)


def find_in_text(text: str, query: str) -> list[tuple[int, int]]:
    """``(start, length)`` of each match of ``query`` in ``text``, not overlapping."""
    query = normalise_query(query)
    if not query:
        return []
    haystack, needle = fold(text), fold(query)
    spans: list[tuple[int, int]] = []
    start = haystack.find(needle)
    while start != -1:
        spans.append((start, len(needle)))
        start = haystack.find(needle, start + len(needle))
    return spans


def find_matches(
    forest: Iterable[TreeNode], query: str, *, skip_hidden: bool = False
) -> list[Match]:
    """Every match of ``query`` in the tree, in reading order. ``skip_hidden`` (study
    mode): not those touching a hidden highlight."""
    if not normalise_query(query):
        return []
    matches: list[Match] = []
    for top in forest:
        for item in top.walk():
            node = item.node
            hidden = blanks(node.content, node.marks) if skip_hidden and node.marks else []
            if node.type is NodeType.EQUATION:
                spans = find_in_source(node.content, query, find_in_text)
            else:
                spans = find_in_text(node_text(node), query)
            matches.extend(
                Match(node.id, start, length)
                for start, length in spans
                if not in_blank(hidden, start, start + length)
            )
    return matches


def reading_order(forest: Iterable[TreeNode]) -> dict[int, int]:
    """Each node id's place in reading order, from 0."""
    return {item.node.id: i for i, item in enumerate(i for top in forest for i in top.walk())}


def _key(order: dict[int, int], node_id: int, start: int) -> tuple[int, int]:
    return order.get(node_id, -1), start


def match_at_or_after(
    matches: Sequence[Match], order: dict[int, int], node_id: int, start: int = 0
) -> int | None:
    """The index of the first match at or after ``start`` in ``node_id``, in reading order.
    Past the last match it wraps to the first. None if there are no matches."""
    if not matches:
        return None
    place = _key(order, node_id, start)
    for index, match in enumerate(matches):
        if _key(order, match.node_id, match.start) >= place:
            return index
    return 0


def match_before(
    matches: Sequence[Match], order: dict[int, int], node_id: int, start: int = 0
) -> int | None:
    """The index of the last match before ``start`` in ``node_id``, in reading order.
    Before the first match it wraps to the last. None if there are no matches."""
    if not matches:
        return None
    place = _key(order, node_id, start)
    for index in range(len(matches) - 1, -1, -1):
        match = matches[index]
        if _key(order, match.node_id, match.start) < place:
            return index
    return len(matches) - 1


def step(index: int, count: int, forward: bool) -> int:
    """The next (or previous) match index, wrapping around at either end."""
    return (index + (1 if forward else -1)) % count


def count_text(count: int, current: int | None) -> str:
    """What the match count says: "3 of 12", "12 matches" before one is chosen."""
    if count == 0:
        return "No matches"
    if current is None:
        return "1 match" if count == 1 else f"{count:,} matches"
    return f"{current + 1:,} of {count:,}"


def short_count_text(count: int, current: int | None) -> str:
    """``count_text`` for a narrow search box: "3/12", or only the number of matches."""
    return f"{count:,}" if count == 0 or current is None else f"{current + 1:,}/{count:,}"
