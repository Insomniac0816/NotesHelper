"""What the reader shows of a node tree: collapsed nodes, hidden counts and chapters.
Must not import Qt.

Collapse state is view state: a set of node ids kept in settings, never in the nodes
table. A collapsed node hides its whole subtree and shows how many nodes it hides.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from notes_helper.core.model import NodeType, TreeNode


def subtree_size(item: TreeNode) -> int:
    """Nodes under ``item``, however deep (not counting ``item``)."""
    return sum(1 for _ in item.walk()) - 1


def hidden_counts(forest: Iterable[TreeNode]) -> dict[int, int]:
    """For every node with children: how many nodes collapsing it would hide."""
    counts: dict[int, int] = {}

    def visit(item: TreeNode) -> int:
        total = 0
        for child in item.children:
            total += 1 + visit(child)
        if item.children:
            counts[item.node.id] = total
        return total

    for top in forest:
        visit(top)
    return counts


def collapsible_ids(forest: Iterable[TreeNode]) -> set[int]:
    """Ids of every node that has children: what Collapse All collapses."""
    return {item.node.id for top in forest for item in top.walk() if item.children}


def prune_collapsed(collapsed: Iterable[int], forest: Iterable[TreeNode]) -> set[int]:
    """The ids in ``collapsed`` that are still nodes with children. A node deleted, or
    left with no children, since the state was saved drops out."""
    return set(collapsed) & collapsible_ids(forest)


def hidden_ids(forest: Iterable[TreeNode], collapsed: Collection[int]) -> set[int]:
    """Ids of the nodes hidden because an ancestor of theirs is collapsed."""
    hidden: set[int] = set()

    def visit(item: TreeNode, under_collapsed: bool) -> None:
        if under_collapsed:
            hidden.add(item.node.id)
        inner = under_collapsed or item.node.id in collapsed
        for child in item.children:
            visit(child, inner)

    for top in forest:
        visit(top, False)
    return hidden


@dataclass(frozen=True)
class VisibleNode:
    item: TreeNode
    depth: int  # 0 for top-level nodes


def visible_nodes(forest: Iterable[TreeNode], collapsed: Collection[int]) -> Iterator[VisibleNode]:
    """The nodes shown, in reading order: everything not under a collapsed node."""

    def visit(item: TreeNode, depth: int) -> Iterator[VisibleNode]:
        yield VisibleNode(item, depth)
        if item.node.id not in collapsed:
            for child in item.children:
                yield from visit(child, depth + 1)

    for top in forest:
        yield from visit(top, 0)


def chapters(forest: Iterable[TreeNode]) -> list[TreeNode]:
    """The chapter nodes of a note, in reading order, however deep."""
    return [item for top in forest for item in top.walk() if item.node.type is NodeType.CHAPTER]


def same_title(a: str, b: str) -> bool:
    """True if two titles read the same, ignoring case and spacing."""
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def encode_ids(ids: Iterable[int]) -> str:
    """Node ids as text for settings: "3,7,12"."""
    return ",".join(str(i) for i in sorted(set(ids)))


def decode_ids(text: object) -> set[int]:
    """Node ids back from settings text. Anything unreadable is skipped."""
    if isinstance(text, list | tuple):  # QSettings may hand back a list for "a,b"
        parts = [str(part) for part in text]
    elif isinstance(text, str | int):
        parts = str(text).split(",")
    else:
        return set()
    ids: set[int] = set()
    for part in parts:
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids
