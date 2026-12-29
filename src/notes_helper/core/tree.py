"""Tree operations on one note's node tree. Must not import Qt.

Every operation is a pure function: it takes a ``Tree`` and returns a new one, leaving the
input unchanged, so a caller (undo, autosave) can keep earlier trees as snapshots.

Invariants of every ``Tree``:

- all nodes belong to the same note, and every ``parent_id`` names a node in the tree;
- no node is its own ancestor;
- siblings have positions 0, 1, 2, ... in order, with no gaps or repeats;
- a table (task 6.9) or an equation (task 7.24) has no children.

Operations that cannot apply raise ``TreeError`` (``TreeCycleError`` for a move under
the node itself or one of its descendants) and change nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace

from notes_helper.core import marks as fmt
from notes_helper.core.marks import Marks
from notes_helper.core.model import CHILDLESS, Node, NodeType, Style, TreeNode
from notes_helper.core.table import Table


class TreeError(ValueError):
    """The operation does not apply to this tree (unknown node, bad position, ...)."""


class TreeCycleError(TreeError):
    """The change would put a node under itself or one of its descendants."""


class TableChildError(TreeError):
    """The change would put a node under a table or an equation: neither ever has
    children."""


class Tree:
    """An immutable tree of one note's nodes: ordered children under each parent.

    ``None`` stands for the top level (nodes whose ``parent_id`` is None).
    """

    __slots__ = ("_children", "_nodes")

    _nodes: dict[int, Node]
    _children: dict[int | None, list[int]]  # only parents that have children

    def __init__(self, nodes: Iterable[Node] = ()) -> None:
        """Build a tree from nodes in any order.

        Siblings are ordered by (position, id) and then renumbered from 0, so the
        positions of the stored nodes may differ from the ones given.
        """
        by_id: dict[int, Node] = {}
        for node in nodes:
            if node.id in by_id:
                raise TreeError(f"node id {node.id} appears twice")
            by_id[node.id] = node
        note_ids = {node.note_id for node in by_id.values()}
        if len(note_ids) > 1:
            raise TreeError(f"nodes come from more than one note: {sorted(note_ids)}")
        groups: dict[int | None, list[Node]] = {}
        for node in by_id.values():
            if node.parent_id is not None and node.parent_id not in by_id:
                raise TreeError(f"node {node.id} has unknown parent {node.parent_id}")
            groups.setdefault(node.parent_id, []).append(node)
        self._nodes = by_id
        self._children = {
            parent_id: [n.id for n in sorted(group, key=lambda n: (n.position, n.id))]
            for parent_id, group in groups.items()
        }
        # Walking down from the top level never enters a cycle, so any node it
        # misses is part of one.
        if sum(1 for _ in self._walk_ids(None)) != len(by_id):
            raise TreeCycleError("some nodes are their own ancestors")
        for parent_id in self._children:
            if parent_id is not None and by_id[parent_id].type in CHILDLESS:
                raise TableChildError(f"{by_id[parent_id].type} {parent_id} has children")
        for parent_id in list(self._children):
            _renumber(self._nodes, self._children, parent_id)

    @classmethod
    def from_forest(cls, forest: Iterable[TreeNode]) -> Tree:
        """Build a tree from the top-level ``TreeNode``s that ``Repository.load_tree`` returns."""
        return cls(item.node for root in forest for item in root.walk())

    @classmethod
    def _make(cls, nodes: dict[int, Node], children: dict[int | None, list[int]]) -> Tree:
        tree = cls.__new__(cls)
        tree._nodes = nodes
        tree._children = children
        return tree

    # Reading

    @property
    def note_id(self) -> int | None:
        """The note all nodes belong to; None for an empty tree."""
        return next(iter(self._nodes.values())).note_id if self._nodes else None

    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._nodes

    def __getitem__(self, node_id: int) -> Node:
        return self._require(node_id)

    def get(self, node_id: int) -> Node | None:
        return self._nodes.get(node_id)

    def __eq__(self, other: object) -> bool:
        # Positions are normalised, so equal nodes mean equal structure.
        return isinstance(other, Tree) and self._nodes == other._nodes

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"Tree(note_id={self.note_id}, nodes={len(self)})"

    def children(self, parent_id: int | None = None) -> list[Node]:
        """The children of ``parent_id`` (top-level nodes for None), in order."""
        if parent_id is not None:
            self._require(parent_id)
        return [self._nodes[i] for i in self._children.get(parent_id, ())]

    def parent(self, node_id: int) -> Node | None:
        parent_id = self._require(node_id).parent_id
        return None if parent_id is None else self._nodes[parent_id]

    def walk(self, parent_id: int | None = None) -> Iterator[Node]:
        """The descendants of ``parent_id`` (the whole tree for None), depth first, in
        reading order. The parent itself is not included."""
        if parent_id is not None:
            self._require(parent_id)
        return (self._nodes[i] for i in self._walk_ids(parent_id))

    def subtree(self, node_id: int) -> list[Node]:
        """The node followed by its descendants, in reading order."""
        return [self._require(node_id), *self.walk(node_id)]

    def is_ancestor(self, ancestor_id: int, node_id: int) -> bool:
        """True if ``ancestor_id`` is the parent, grandparent, ... of ``node_id``."""
        self._require(ancestor_id)
        parent_id = self._require(node_id).parent_id
        while parent_id is not None:
            if parent_id == ancestor_id:
                return True
            parent_id = self._nodes[parent_id].parent_id
        return False

    def nodes(self) -> list[Node]:
        """Every node, in reading order."""
        return list(self.walk())

    def to_forest(self) -> list[TreeNode]:
        """The tree as top-level ``TreeNode``s with their children, like ``load_tree``."""

        def build(node_id: int) -> TreeNode:
            children = [build(i) for i in self._children.get(node_id, ())]
            return TreeNode(self._nodes[node_id], children)

        return [build(i) for i in self._children.get(None, ())]

    # Helpers

    def _require(self, node_id: int) -> Node:
        try:
            return self._nodes[node_id]
        except KeyError:
            raise TreeError(f"no node {node_id} in this tree") from None

    def _require_parent(self, parent_id: int | None) -> None:
        """A node that can take children: raises for an unknown node, a table or an
        equation."""
        if parent_id is not None and self._require(parent_id).type in CHILDLESS:
            raise TableChildError(f"node {parent_id} cannot have children")

    def _walk_ids(self, parent_id: int | None) -> Iterator[int]:
        stack = list(reversed(self._children.get(parent_id, ())))
        while stack:
            node_id = stack.pop()
            yield node_id
            stack.extend(reversed(self._children.get(node_id, ())))


class _Draft:
    """Copy-on-write working state for building the next tree from an existing one."""

    def __init__(self, tree: Tree) -> None:
        self.nodes = dict(tree._nodes)
        self.children = dict(tree._children)  # lists are shared until taken

    def take(self, parent_id: int | None) -> list[int]:
        """A private, editable copy of the child list of ``parent_id``."""
        ids = list(self.children.get(parent_id, ()))
        self.children[parent_id] = ids
        return ids

    def renumber(self, parent_id: int | None) -> None:
        _renumber(self.nodes, self.children, parent_id)

    def done(self) -> Tree:
        return Tree._make(self.nodes, self.children)


def _renumber(
    nodes: dict[int, Node], children: dict[int | None, list[int]], parent_id: int | None
) -> None:
    """Give the children of ``parent_id`` that parent and positions 0, 1, 2, ..."""
    ids = children.get(parent_id)
    if not ids:
        children.pop(parent_id, None)
        return
    for position, node_id in enumerate(ids):
        node = nodes[node_id]
        if node.parent_id != parent_id or node.position != position:
            nodes[node_id] = replace(node, parent_id=parent_id, position=position)


def _check_index(index: int | None, size: int) -> int:
    """The insertion index among ``size`` siblings: None means after the last one."""
    if index is None:
        return size
    if not 0 <= index <= size:
        raise TreeError(f"position {index} is outside 0..{size}")
    return index


# Operations


def insert(tree: Tree, node: Node, parent_id: int | None = None, index: int | None = None) -> Tree:
    """Add a new childless ``node`` under ``parent_id`` (None: top level) at ``index``
    among its siblings (None: after the last one).

    The node's own ``parent_id`` and ``position`` are ignored and set from the arguments.
    """
    if node.id in tree:
        raise TreeError(f"node {node.id} is already in the tree")
    if tree.note_id is not None and node.note_id != tree.note_id:
        raise TreeError(f"node {node.id} belongs to note {node.note_id}, not {tree.note_id}")
    tree._require_parent(parent_id)
    draft = _Draft(tree)
    siblings = draft.take(parent_id)
    siblings.insert(_check_index(index, len(siblings)), node.id)
    draft.nodes[node.id] = node
    draft.renumber(parent_id)
    return draft.done()


def move(tree: Tree, node_id: int, parent_id: int | None, index: int | None = None) -> Tree:
    """Move a node, with its whole subtree, under ``parent_id`` (None: top level).

    ``index`` is the node's position among its new siblings once moved (None: last).
    Raises ``TreeCycleError`` if ``parent_id`` is the node or one of its descendants.
    """
    return move_many(tree, [node_id], parent_id, index)


def move_many(
    tree: Tree, node_ids: Iterable[int], parent_id: int | None, index: int | None = None
) -> Tree:
    """Move several nodes, each with its subtree, under ``parent_id`` as one change.

    The moved nodes end up next to each other in reading order, the first at ``index``
    among the new siblings (None: after the last one). A selected node that is inside
    another selected node's subtree moves along with it and stays where it is in that
    subtree. Raises ``TreeCycleError`` if ``parent_id`` is inside any moved subtree.
    """
    selected = set(node_ids)
    for node_id in selected:
        tree._require(node_id)
    tree._require_parent(parent_id)
    tops = [
        n.id for n in tree.walk() if n.id in selected and not _has_ancestor_in(tree, n, selected)
    ]
    if not tops:
        return tree
    if parent_id is not None:
        for node_id in tops:
            if parent_id == node_id or tree.is_ancestor(node_id, parent_id):
                raise TreeCycleError(
                    f"node {node_id} cannot move under itself or its descendant {parent_id}"
                )
    draft = _Draft(tree)
    moving = set(tops)
    for old_parent in {tree[i].parent_id for i in tops}:
        draft.children[old_parent] = [i for i in draft.take(old_parent) if i not in moving]
        draft.renumber(old_parent)
    siblings = draft.take(parent_id)
    at = _check_index(index, len(siblings))
    siblings[at:at] = tops
    draft.renumber(parent_id)
    return draft.done()


def _has_ancestor_in(tree: Tree, node: Node, ids: set[int]) -> bool:
    parent_id = node.parent_id
    while parent_id is not None:
        if parent_id in ids:
            return True
        parent_id = tree[parent_id].parent_id
    return False


def indent(tree: Tree, node_id: int) -> Tree:
    """Make the node, with its subtree, the last child of its previous sibling.

    Raises ``TreeError`` for a node with no previous sibling.
    """
    node = tree[node_id]
    if node.position == 0:
        raise TreeError(f"node {node_id} has no previous sibling to indent under")
    new_parent = tree.children(node.parent_id)[node.position - 1]
    return move(tree, node_id, new_parent.id)


def outdent(tree: Tree, node_id: int) -> Tree:
    """Move the node, with its subtree, to just after its parent. Siblings that came
    after it stay with the old parent.

    Raises ``TreeError`` for a top-level node.
    """
    parent = tree.parent(node_id)
    if parent is None:
        raise TreeError(f"node {node_id} is already at the top level")
    return move(tree, node_id, parent.parent_id, parent.position + 1)


def remove_line(tree: Tree, node_id: int) -> Tree:
    """Delete one node and promote its children into its place, in order."""
    node = tree[node_id]
    draft = _Draft(tree)
    siblings = draft.take(node.parent_id)
    siblings[node.position : node.position + 1] = draft.children.pop(node_id, [])
    del draft.nodes[node_id]
    draft.renumber(node.parent_id)
    return draft.done()


def drop_block(tree: Tree, node_id: int) -> Tree:
    """Delete the node and its whole subtree."""
    doomed = [n.id for n in tree.subtree(node_id)]
    parent_id = tree[node_id].parent_id
    draft = _Draft(tree)
    draft.take(parent_id).remove(node_id)
    for i in doomed:
        del draft.nodes[i]
        draft.children.pop(i, None)
    draft.renumber(parent_id)
    return draft.done()


def split(tree: Tree, node_id: int, at: int, new_id: int) -> Tree:
    """Cut the node's text at ``at``: it keeps the text before, and a new childless node
    ``new_id`` holding the text after goes right after it, as its next sibling, with the
    same type and style. The node keeps its children. The formatting is cut at ``at``
    too. A callout (task 8.13) or flashcard (task 8.8) is not copied: one of the two is it,
    the node, or the new one if it takes all the text of a node with nothing under it.

    Splitting a picture's caption makes a line (a picture is never copied). The new node
    keeps the source page if it holds text from it, and has none if it starts empty (the
    student will write it).
    """
    node = tree[node_id]
    if node.type in CHILDLESS:
        raise TreeError(f"a {node.type} cannot be split")
    if not 0 <= at <= len(node.content):
        raise TreeError(f"split position {at} is outside 0..{len(node.content)}")
    if new_id in tree:
        raise TreeError(f"node {new_id} is already in the tree")
    after = node.content[at:]
    image = node.type is NodeType.IMAGE
    style, plain = node.style, replace(node.style, callout=None, card=None)
    moves = at == 0 and bool(after) and not tree.children(node_id)
    new = replace(
        node,
        id=new_id,
        style=style if moves else plain,
        type=NodeType.LINE if image else node.type,
        content=after,
        source_page=node.source_page if after.strip() else None,
        image_path=None,
        graph=None,
        marks=fmt.cut(node.marks, at, len(node.content)),
    )
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(
        node,
        content=node.content[:at],
        marks=fmt.cut(node.marks, 0, at),
        style=plain if moves else style,
    )
    siblings = draft.take(node.parent_id)
    siblings.insert(node.position + 1, new_id)
    draft.nodes[new_id] = new
    draft.renumber(node.parent_id)
    return draft.done()


def merge(tree: Tree, node_id: int, into_id: int) -> Tree:
    """Join the node's text onto the end of ``into_id``'s text and delete the node.
    ``into_id`` keeps its own type and style; the node's children move to the end of its
    children, in order.

    Pictures neither merge nor take a merge: raises ``TreeError`` if either is an image,
    and ``TreeCycleError`` if ``into_id`` is inside the node's subtree.
    """
    node, into = tree[node_id], tree[into_id]
    if node_id == into_id or tree.is_ancestor(node_id, into_id):
        raise TreeCycleError(f"node {node_id} cannot merge into its own subtree")
    if NodeType.IMAGE in (node.type, into.type):
        raise TreeError("pictures cannot be merged")
    if {node.type, into.type} & CHILDLESS:
        raise TreeError("tables and equations cannot be merged")
    draft = _Draft(tree)
    draft.take(node.parent_id).remove(node_id)
    draft.renumber(node.parent_id)
    moving = draft.children.pop(node_id, [])
    del draft.nodes[node_id]
    joined = fmt.join(into.marks, len(into.content), node.marks, len(node.content))
    draft.nodes[into_id] = replace(into, content=into.content + node.content, marks=joined)
    if moving:
        draft.take(into_id).extend(moving)
        draft.renumber(into_id)
    return draft.done()


def insert_many(
    tree: Tree, nodes: Iterable[Node], parent_id: int | None = None, index: int | None = None
) -> Tree:
    """Add several new childless nodes next to each other under ``parent_id``, the first
    at ``index`` among the siblings (None: after the last one)."""
    new = list(nodes)
    seen: set[int] = set()
    for node in new:
        if node.id in tree or node.id in seen:
            raise TreeError(f"node {node.id} is already in the tree")
        seen.add(node.id)
        if tree.note_id is not None and node.note_id != tree.note_id:
            raise TreeError(f"node {node.id} belongs to note {node.note_id}, not {tree.note_id}")
    tree._require_parent(parent_id)
    if not new:
        return tree
    draft = _Draft(tree)
    siblings = draft.take(parent_id)
    at = _check_index(index, len(siblings))
    siblings[at:at] = [node.id for node in new]
    for node in new:
        draft.nodes[node.id] = node
    draft.renumber(parent_id)
    return draft.done()


def insert_tree(
    tree: Tree, nodes: Iterable[Node], parent_id: int | None = None, index: int | None = None
) -> Tree:
    """Add new nodes with children of their own (pasted rows, task 6.5) as one change.

    ``nodes`` come in reading order. A node whose ``parent_id`` names an earlier node of
    ``nodes`` stays under it, after its earlier children; the others are the roots, which
    go next to each other under ``parent_id``, the first at ``index`` among the siblings
    (None: after the last one). The roots' own ``parent_id`` and every ``position`` are
    ignored.
    """
    new = list(nodes)
    by_new = {node.id: node for node in new}
    seen: set[int] = set()
    kids: dict[int, list[int]] = {}
    roots: list[int] = []
    for node in new:
        if node.id in tree or node.id in seen:
            raise TreeError(f"node {node.id} is already in the tree")
        if tree.note_id is not None and node.note_id != tree.note_id:
            raise TreeError(f"node {node.id} belongs to note {node.note_id}, not {tree.note_id}")
        if node.parent_id in seen:
            if by_new[node.parent_id].type in CHILDLESS:
                raise TableChildError(f"node {node.parent_id} cannot have children")
            kids.setdefault(node.parent_id, []).append(node.id)
        else:
            roots.append(node.id)
        seen.add(node.id)
    tree._require_parent(parent_id)
    if not new:
        return tree
    draft = _Draft(tree)
    siblings = draft.take(parent_id)
    at = _check_index(index, len(siblings))
    siblings[at:at] = roots
    for node in new:
        draft.nodes[node.id] = node
    for owner, children in kids.items():
        draft.children[owner] = children
        draft.renumber(owner)
    draft.renumber(parent_id)
    return draft.done()


def change_type(tree: Tree, node_id: int, type: NodeType) -> Tree:
    """Change the node's type, keeping its place and children. A node that stops being
    an image loses its picture or graph (its caption stays as the text); a node that
    becomes one loses its formatting (captions are plain text). Tables and equations
    neither change type nor are changed into here: raises ``TreeError`` (an equation is
    made with ``make_equation``)."""
    node = tree[node_id]
    type = NodeType(type)
    if type == node.type:
        return tree
    if {type, node.type} & CHILDLESS:
        raise TreeError(f"a {node.type} cannot become a {type}")
    image = type == NodeType.IMAGE
    image_path = node.image_path if image else None
    draft = _Draft(tree)
    marks = () if image else node.marks
    graph = node.graph if image else None
    draft.nodes[node_id] = replace(node, type=type, image_path=image_path, graph=graph, marks=marks)
    return draft.done()


def make_equation(tree: Tree, node_id: int, source: str) -> Tree:
    """Turn a childless picture or text row into an equation (task 7.24) holding the LaTeX
    ``source``, in place: "Type this equation..." on an imported equation picture, or a row
    typed as ``$$...$$``. It loses its picture file (deleted with the rest once nothing
    uses it) and keeps only a whole-row highlight. Raises ``TreeError`` for a node with
    children, a table, or one that is an equation already."""
    node = tree[node_id]
    if node.type in CHILDLESS:
        raise TreeError(f"a {node.type} cannot become an equation")
    if tree.children(node_id):
        raise TableChildError(f"node {node_id} has children: an equation cannot")
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(
        node,
        type=NodeType.EQUATION,
        content=source,
        image_path=None,
        graph=None,
        marks=fmt.whole_highlight(node.marks, len(source)),
    )
    return draft.done()


def set_graph(tree: Tree, node_id: int, graph: str) -> Tree:
    """Change the source of a graph (task 8.10); its caption stays. Raises ``TreeError``
    for a node that is not one."""
    node = tree[node_id]
    if node.graph is None:
        raise TreeError(f"node {node_id} is not a graph")
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(node, graph=graph)
    return draft.done()


def set_source_page(tree: Tree, node_id: int, page: int | None) -> Tree:
    """Link the node to ``page`` of the note's PDF (task 8.16), or to none (None). Its
    children keep the pages they have. Raises ``TreeError`` for a page below 1."""
    node = tree[node_id]
    if page is not None and page < 1:
        raise TreeError(f"there is no page {page}")
    if page == node.source_page:
        return tree
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(node, source_page=page)
    return draft.done()


def _whole_links(node: Node, content: str, marks: Marks) -> Marks:
    """``marks`` of the row's new text without the links that lost or gained a part of their
    own: a link is one piece, so what is left of it is plain text."""
    was: dict[int, set[str]] = {}
    for start, end, target in fmt.link_marks(node.marks):
        was.setdefault(target, set()).add(node.content[start:end])
    broken = {
        fmt.Mark(start, end, fmt.Link(target))
        for start, end, target in fmt.link_marks(marks)
        if target in was and content[start:end] not in was[target]
    }
    return tuple(m for m in marks if m not in broken) if broken else marks


def set_content(tree: Tree, node_id: int, content: str, marks: Marks | None = None) -> Tree:
    """Change the node's text (for an image, its caption) and its formatting: ``marks``
    as given, or None to move the formatting it had along with the edit. A picture's
    caption stays plain text."""
    node = tree[node_id]
    if node.type is NodeType.TABLE:
        content = Table.from_json(content).to_json()  # always a valid table
        new_marks: Marks = ()
    elif node.type is NodeType.IMAGE:
        new_marks = ()
    elif node.type is NodeType.EQUATION:  # highlighted as a whole, or not at all
        new_marks = fmt.whole_highlight(node.marks if marks is None else marks, len(content))
    elif marks is None:
        new_marks = fmt.adjust(node.marks, node.content, content)
    else:
        new_marks = _whole_links(node, content, fmt.normalise(marks, len(content)))
    if content == node.content and new_marks == node.marks:
        return tree
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(node, content=content, marks=new_marks)
    return draft.done()


def set_texts(tree: Tree, texts: Mapping[int, tuple[str, Marks]]) -> Tree:
    """Give several rows their text and marks as they are, at once (a link's new title)."""
    if not texts:
        return tree
    draft = _Draft(tree)
    for node_id, (content, marks) in texts.items():
        draft.nodes[node_id] = replace(tree[node_id], content=content, marks=marks)
    return draft.done()


def set_marks(tree: Tree, node_id: int, marks: Marks) -> Tree:
    """Change the node's formatting (bold, italic, code, formula), keeping its text.
    A picture's caption stays plain: nothing changes."""
    node = tree[node_id]
    plain = node.type in (NodeType.IMAGE, NodeType.TABLE)
    if plain:
        new_marks: Marks = ()
    elif node.type is NodeType.EQUATION:
        new_marks = fmt.whole_highlight(marks, len(node.content))
    else:
        new_marks = fmt.normalise(marks, len(node.content))
    if new_marks == node.marks:
        return tree
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(node, marks=new_marks)
    return draft.done()


def set_style(tree: Tree, node_id: int, style: Style) -> Tree:
    """Change the node's text size and colour."""
    node = tree[node_id]
    if style == node.style:
        return tree
    draft = _Draft(tree)
    draft.nodes[node_id] = replace(node, style=style)
    return draft.done()


# Differences between trees


Changes = Mapping[int, Node | None]
"""Node ids and what they become: a node (added or changed) or None (deleted)."""


def diff(old: Tree, new: Tree) -> dict[int, Node | None]:
    """The changes that turn ``old`` into ``new``: ``patch(old, diff(old, new)) == new``."""
    changes: dict[int, Node | None] = {}
    old_nodes, new_nodes = old._nodes, new._nodes
    for node_id, node in new_nodes.items():
        before = old_nodes.get(node_id)
        # Operations share untouched Node objects, so most checks stop at `is`.
        if before is not node and before != node:
            changes[node_id] = node
    for node_id in old_nodes.keys() - new_nodes.keys():
        changes[node_id] = None
    return changes


def patch(tree: Tree, changes: Changes) -> Tree:
    """The tree with ``changes`` applied. Raises ``TreeError`` if the result is not a
    valid tree (and changes nothing)."""
    if not changes:
        return tree
    nodes = dict(tree._nodes)
    for node_id, node in changes.items():
        if node is None:
            nodes.pop(node_id, None)
        else:
            nodes[node_id] = node
    return Tree(nodes.values())
