"""Which nodes are selected in edit mode (task 4.3). Must not import Qt.

A click selects one node, Ctrl/Cmd+click adds or removes one, and Shift+click selects
the range from the anchor (the last node clicked) to the clicked one, in the order the
rows are shown. Selecting a parent selects its children for moves (indent, outdent,
delete, move under), not for text edits (type, size, colour).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from notes_helper.core.toolbar import in_order
from notes_helper.core.tree import Tree


class Selection:
    def __init__(self) -> None:
        self._ids: set[int] = set()
        self._anchor: int | None = None

    @property
    def ids(self) -> frozenset[int]:
        return frozenset(self._ids)

    @property
    def anchor(self) -> int | None:
        return self._anchor

    def __len__(self) -> int:
        return len(self._ids)

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._ids

    def click(self, node_id: int) -> None:
        """Select only this node."""
        self._ids = {node_id}
        self._anchor = node_id

    def toggle(self, node_id: int) -> None:
        """Ctrl/Cmd+click: add the node, or remove it if it was selected."""
        if node_id in self._ids:
            self._ids.discard(node_id)
        else:
            self._ids.add(node_id)
        self._anchor = node_id

    def extend(self, order: Sequence[int], node_id: int) -> None:
        """Shift+click: the nodes from the anchor to ``node_id`` in ``order`` (the rows as
        shown). With no anchor in ``order``, a plain click. The anchor stays put."""
        if self._anchor is None or self._anchor not in order or node_id not in order:
            self.click(node_id)
            return
        a, b = order.index(self._anchor), order.index(node_id)
        lo, hi = min(a, b), max(a, b)
        self._ids = set(order[lo : hi + 1])

    def clear(self) -> None:
        self._ids.clear()
        self._anchor = None

    def retain(self, present: Iterable[int]) -> None:
        """Forget ids no longer shown (after an edit or undo)."""
        keep = set(present)
        self._ids &= keep
        if self._anchor not in keep:
            self._anchor = None

    def restore(self, ids: Iterable[int], anchor: int | None) -> None:
        self._ids, self._anchor = set(ids), anchor


def for_text(tree: Tree, ids: Iterable[int]) -> list[int]:
    """Text edits act on the selected nodes alone, in reading order."""
    return in_order(tree, ids)


def for_moves(tree: Tree, ids: Iterable[int]) -> list[int]:
    """Moves carry each selected node's whole subtree: the selected nodes and all their
    descendants, in reading order."""
    picked = {i for i in ids if i in tree}
    return [
        n.id
        for n in tree.walk()
        if n.id in picked or any(tree.is_ancestor(p, n.id) for p in picked)
    ]
