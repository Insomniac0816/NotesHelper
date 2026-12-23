"""Text rules for editing a note in place (task 4.1). Must not import Qt."""

from __future__ import annotations

import bisect
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree, diff

# Bullet marks a pasted list may carry. "•" counts with or without a space after it;
# "-" and "*" only with one, so "-5 °C" and "*args" stay as they are. Numbering such as
# "1." is real content and is kept.
_BULLET: Final = re.compile(r"^(?:•\s*|[-*]\s+)")
_LINE_BREAKS: Final = re.compile(r"\r\n|[\n\r\u2028\u2029\v\f\x1c\x1d\x1e\x85]")


def pasted_lines(text: str) -> list[str]:
    """The non-empty lines of pasted text, each without a leading bullet mark and the
    spaces around it."""
    lines = []
    for raw in _LINE_BREAKS.split(text):
        line = _BULLET.sub("", raw.strip()).strip()
        if line:
            lines.append(line)
    return lines


# Typing "# " at the start of a node makes it a heading (task 6.6). The only Markdown
# trigger: "1. ", "- " and "> " stay text, as there are no list or quote types.
HEADING_MARK: Final = "# "
_HEADING_MARK_TYPES: Final = frozenset({NodeType.CHAPTER, NodeType.BLOCK, NodeType.LINE})


def heading_mark(content: str, type: NodeType) -> str | None:
    """The text a node of ``type`` keeps when ``content`` starting with "# " turns it into
    a heading, or None if it stays as it is (no mark, already a heading, a picture's
    caption or a table)."""
    if type not in _HEADING_MARK_TYPES or not content.startswith(HEADING_MARK):
        return None
    return content[len(HEADING_MARK) :]


def is_multiline(text: str) -> bool:
    """True if pasting ``text`` should make one node per line: it holds more than one
    non-empty line."""
    return len(pasted_lines(text)) > 1


def one_line(text: str) -> str:
    """``text`` as a single line: line breaks become spaces, runs of spaces one space,
    and the ends trimmed. For the note title."""
    return " ".join(text.split())


@dataclass(frozen=True)
class EditSummary:
    """How an edited tree differs from the saved one, by node id."""

    added: frozenset[int]  # new nodes
    edited: frozenset[int]  # text, formatting, type, style, picture or page changed, or moved
    removed: frozenset[int]  # saved nodes that are gone

    @property
    def marked(self) -> frozenset[int]:
        """The nodes on the page that differ from the saved note."""
        return self.added | self.edited

    @property
    def empty(self) -> bool:
        return not (self.added or self.edited or self.removed)

    @property
    def text(self) -> str:
        """ "2 edited, 1 added, 3 removed", leaving out what is 0; "no changes"."""
        parts = [
            f"{len(ids):,} {word}"
            for ids, word in (
                (self.edited, "edited"),
                (self.added, "added"),
                (self.removed, "removed"),
            )
            if ids
        ]
        return ", ".join(parts) if parts else "no changes"


def reordered(saved: Tree, edited: Tree, parents: Iterable[int | None] | None = None) -> set[int]:
    """The nodes whose order among their siblings changed (task 6.7): under each parent,
    the nodes outside the longest run left in their saved order. Moving one row past
    others marks that row alone (swapping two neighbours marks both: either may have
    moved), and a node that only shifted because one was added, removed or moved near it
    is not marked. ``parents`` limits the check to the
    children of those parents (default: every parent)."""
    moved: set[int] = set()
    if parents is None:
        parents = {None, *(n.id for n in edited.walk())}
    for parent_id in set(parents):
        if parent_id is not None and parent_id not in edited:
            continue
        if parent_id is not None and parent_id not in saved:
            continue
        old_index = {n.id: i for i, n in enumerate(saved.children(parent_id))}
        kept = [n.id for n in edited.children(parent_id) if n.id in old_index]
        stay = _surely_kept([old_index[i] for i in kept])
        moved.update(node_id for k, node_id in enumerate(kept) if k not in stay)
    return moved


def _rising_lengths(values: list[int]) -> list[int]:
    """For each index, the length of the longest strictly rising run (not necessarily
    adjacent) of ``values`` that ends there."""
    tails: list[int] = []  # tails[n]: the smallest end value of a run of length n + 1
    lengths = []
    for value in values:
        n = bisect.bisect_left(tails, value)
        if n == len(tails):
            tails.append(value)
        else:
            tails[n] = value
        lengths.append(n + 1)
    return lengths


def _surely_kept(values: list[int]) -> set[int]:
    """The indexes in every longest strictly rising run of ``values``: the nodes that
    surely kept their place. When two runs tie (two rows swapped), the trees cannot tell
    which one moved, so neither counts as kept."""
    ending = _rising_lengths(values)
    starting = _rising_lengths([-v for v in reversed(values)])[::-1]
    best = max(ending, default=0)
    on_some = [k for k in range(len(values)) if ending[k] + starting[k] - 1 == best]
    per_length = Counter(ending[k] for k in on_some)
    return {k for k in on_some if per_length[ending[k]] == 1}


def edit_summary(saved: Tree, edited: Tree) -> EditSummary:
    """What changed from ``saved`` to ``edited``. A node that only shifted among its
    siblings (because one was added or removed near it) does not count as edited; one
    moved past its siblings does (see ``reordered``)."""
    added: set[int] = set()
    changed: set[int] = set()
    removed: set[int] = set()
    changes = diff(saved, edited)
    for node_id, node in changes.items():
        if node is None:
            removed.add(node_id)
        elif node_id not in saved:
            added.add(node_id)
        else:
            old = saved[node_id]
            if (
                (old.content, old.marks, old.type, old.style, old.parent_id)
                != (node.content, node.marks, node.type, node.style, node.parent_id)
                or old.image_path != node.image_path
                or old.graph != node.graph
                or old.source_page != node.source_page
            ):
                changed.add(node_id)
    shuffled = {n.parent_id for n in changes.values() if n is not None and n.id in saved}
    changed.update(reordered(saved, edited, shuffled))
    return EditSummary(frozenset(added), frozenset(changed), frozenset(removed))
