"""Hoisting (task 6.2): one node and its subtree shown as if it were the whole note.
Must not import Qt.

Hoist is view state, kept per note with the scroll position, never in the tree. The
hoisted node is the branch's root; the branch is the root and its descendants.

- ``branch_forest`` is what the page shows: the root alone at the top, or the whole note
  when nothing is hoisted (or the root is gone).
- ``path_to`` is the breadcrumb: the root's ancestors from the top, then the root.
- ``fallback`` is where the view goes when the root disappears (deleted, undone,
  cancelled): the nearest ancestor that is still there, else the whole note.
- ``keeps_branch`` is the editing rule: an edit may not take a node of the branch, or a
  node it makes, outside the branch (outdenting the root's children past it, moving a
  block up past the root, Enter at the root making a sibling). Deleting the root is
  allowed: the view falls back to its parent.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

from notes_helper.core.model import Node, TreeNode
from notes_helper.core.tree import Tree


def find(forest: Iterable[TreeNode], node_id: int) -> TreeNode | None:
    """The ``TreeNode`` of ``node_id`` in ``forest``, or None."""
    for root in forest:
        for item in root.walk():
            if item.node.id == node_id:
                return item
    return None


def branch_forest(forest: list[TreeNode], root: int | None) -> list[TreeNode]:
    """What the page shows: the hoisted root with its subtree, or the whole forest."""
    if root is None:
        return forest
    item = find(forest, root)
    return forest if item is None else [item]


def path_to(forest: Iterable[TreeNode], root: int) -> list[Node]:
    """The root's ancestors from the top level down, then the root itself; [] if the
    root is not in ``forest``."""

    def walk(items: Iterable[TreeNode], above: list[Node]) -> list[Node] | None:
        for item in items:
            here = [*above, item.node]
            if item.node.id == root:
                return here
            found = walk(item.children, here)
            if found is not None:
                return found
        return None

    return walk(forest, []) or []


def fallback(path: Sequence[int], present: Collection[int]) -> int | None:
    """The deepest id of ``path`` (top first, the old root last) still ``present``; None
    for the whole note."""
    for node_id in reversed(path):
        if node_id in present:
            return node_id
    return None


def in_branch(tree: Tree, root: int, node_id: int) -> bool:
    """True if ``node_id`` is the root or one of its descendants."""
    return node_id == root or (node_id in tree and tree.is_ancestor(root, node_id))


def keeps_branch(before: Tree, after: Tree, root: int | None) -> bool:
    """True if the edit from ``before`` to ``after`` keeps every node of the branch, and
    every new node, inside the branch (or nothing is hoisted, or the root went)."""
    if root is None or root not in before or root not in after:
        return True
    for node in after.walk():
        was_inside = node.id not in before or in_branch(before, root, node.id)
        if was_inside and not in_branch(after, root, node.id):
            return False
    return True
