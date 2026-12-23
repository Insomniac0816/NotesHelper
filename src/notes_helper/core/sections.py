"""The outline's sections (task 6.3): a note's chapters and headings, nested as in
the note, with the body left out. Must not import Qt.

- ``sections`` builds the entries. A chapter or heading under a block or line (not under
  another chapter or heading) still shows, under the nearest chapter or heading above it
  in the tree: only the body is left out, never a section.
- ``limit_depth`` cuts the entries to the Outline depth setting (task 6.15).
- ``section_at`` is the section a node is read in: the last chapter or heading at or
  before it in reading order. The outline highlights it for the row at the top of the page.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core.model import NodeType, TreeNode

SECTION_TYPES: Final = frozenset({NodeType.CHAPTER, NodeType.HEADING})
UNTITLED: Final = {NodeType.CHAPTER: "Untitled chapter", NodeType.HEADING: "Untitled heading"}


@dataclass(frozen=True)
class Section:
    node_id: int
    type: NodeType  # CHAPTER or HEADING
    text: str  # the node's text, or "Untitled ..." when it has none
    page: int | None  # source_page: None for a section not linked to a page
    children: tuple[Section, ...] = ()

    def walk(self) -> Iterator[Section]:
        """This section, then the ones under it, depth first."""
        yield self
        for child in self.children:
            yield from child.walk()


def label(item: TreeNode) -> str:
    """A section's text on one line, or "Untitled chapter" / "Untitled heading"."""
    text = " ".join(item.node.content.split())
    return text or UNTITLED.get(item.node.type, "Untitled")


def sections(forest: Iterable[TreeNode]) -> tuple[Section, ...]:
    """The chapters and headings of ``forest``, nested as in the note."""

    def collect(items: Iterable[TreeNode]) -> list[Section]:
        found: list[Section] = []
        for item in items:
            inner = collect(item.children)
            if item.node.type in SECTION_TYPES:
                node = item.node
                found.append(
                    Section(node.id, node.type, label(item), node.source_page, tuple(inner))
                )
            else:
                found.extend(inner)  # the body is left out; sections under it move up
        return found

    return tuple(collect(forest))


def limit_depth(entries: tuple[Section, ...], headings: int | None) -> tuple[Section, ...]:
    """``entries`` with at most ``headings`` levels of headings under the chapters (task
    6.15, the Outline depth setting): 0 lists the chapters only, None every level. A
    heading's level counts the headings it sits in, itself included. A chapter stays unless
    the heading it sits in goes.
    The deeper headings stay in the note: an entry still jumps to its whole section."""
    if headings is None:
        return entries

    def keep(items: tuple[Section, ...], level: int) -> tuple[Section, ...]:
        kept: list[Section] = []
        for item in items:
            depth = level + (item.type is NodeType.HEADING)
            if depth > headings:
                continue
            kept.append(replace(item, children=keep(item.children, depth)))
        return tuple(kept)

    return keep(entries, 0)


def section_ids(entries: Iterable[Section]) -> list[int]:
    """Every section's id, in reading order."""
    return [s.node_id for top in entries for s in top.walk()]


def section_at(forest: Iterable[TreeNode], node_id: int) -> int | None:
    """The chapter or heading ``node_id`` is read in: the last one at or before it in
    reading order. None if no section comes before it, or the note has no such node."""
    last: int | None = None
    for top in forest:
        for item in top.walk():
            if item.node.type in SECTION_TYPES:
                last = item.node.id
            if item.node.id == node_id:
                return last
    return None
