"""Tests for notes_helper.core.tree.

Trees are written as indented outlines (two spaces per level). Each line is a node whose
content is the label, with ids 1, 2, 3, ... in reading order, so ``ids["A1"]`` is the id
of the node labelled A1.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import replace
from textwrap import dedent

import pytest

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.tree import (
    Tree,
    TreeCycleError,
    TreeError,
    change_type,
    diff,
    drop_block,
    indent,
    insert,
    move,
    move_many,
    outdent,
    patch,
    remove_line,
    set_content,
    set_style,
)

NOTE = 7


def node(
    id_: int,
    content: str = "",
    parent_id: int | None = None,
    position: int = 0,
    type_: NodeType = NodeType.LINE,
    note_id: int = NOTE,
    image_path: str | None = None,
) -> Node:
    return Node(
        id=id_,
        note_id=note_id,
        parent_id=parent_id,
        position=position,
        type=type_,
        content=content,
        style=Style(),
        source_page=1,
        image_path=image_path,
    )


def make(outline: str) -> tuple[Tree, dict[str, int]]:
    """A tree from an indented outline, and its ids by label."""
    nodes: list[Node] = []
    ids: dict[str, int] = {}
    stack: list[int] = []  # ids of the open ancestors, by depth
    counts: dict[int | None, int] = {}
    for line in dedent(outline).strip("\n").splitlines():
        depth = (len(line) - len(line.lstrip())) // 2
        label = line.strip()
        del stack[depth:]
        parent_id = stack[-1] if stack else None
        position = counts.get(parent_id, 0)
        counts[parent_id] = position + 1
        id_ = len(nodes) + 1
        nodes.append(node(id_, label, parent_id, position))
        ids[label] = id_
        stack.append(id_)
    tree = Tree(nodes)
    check(tree)
    return tree, ids


def outline(tree: Tree) -> str:
    """The tree as an indented outline of contents, checking its invariants first."""
    check(tree)
    lines: list[str] = []

    def visit(parent_id: int | None, depth: int) -> None:
        for child in tree.children(parent_id):
            lines.append("  " * depth + child.content)
            visit(child.id, depth + 1)

    visit(None, 0)
    return "\n".join(lines)


def expect(text: str) -> str:
    return dedent(text).strip("\n")


def check(tree: Tree) -> None:
    """The invariants every tree must keep."""
    seen: list[int] = []

    def visit(parent_id: int | None) -> None:
        children = tree.children(parent_id)
        assert [c.position for c in children] == list(range(len(children)))
        for child in children:
            assert child.parent_id == parent_id
            assert child.note_id == tree.note_id
            seen.append(child.id)
            visit(child.id)

    visit(None)
    assert sorted(seen) == sorted(n.id for n in tree.walk())
    assert len(seen) == len(set(seen)) == len(tree)


BASIC = """
A
  A1
    A1a
  A2
B
C
  C1
"""


# Building and reading


def test_empty_tree() -> None:
    tree = Tree()
    assert len(tree) == 0
    assert tree.note_id is None
    assert tree.children() == []
    assert list(tree.walk()) == []
    assert tree.to_forest() == []
    assert tree == Tree.from_forest([])


def test_constructor_orders_siblings_and_closes_position_gaps() -> None:
    tree = Tree(
        [
            node(1, "B", position=5),
            node(2, "A", position=2),
            node(3, "C", position=5),  # same position as B: the lower id comes first
            node(4, "B1", parent_id=1, position=9),
        ]
    )
    assert outline(tree) == expect("""
        A
        B
          B1
        C
    """)
    assert [n.position for n in tree.children()] == [0, 1, 2]
    assert tree[4].position == 0


@pytest.mark.parametrize(
    ("nodes", "message"),
    [
        ([node(1), node(1)], "twice"),
        ([node(1), node(2, note_id=NOTE + 1)], "more than one note"),
        ([node(1, parent_id=9)], "unknown parent"),
    ],
)
def test_constructor_rejects_bad_nodes(nodes: list[Node], message: str) -> None:
    with pytest.raises(TreeError, match=message):
        Tree(nodes)


@pytest.mark.parametrize(
    "nodes",
    [
        [node(1, parent_id=1)],
        [node(1, parent_id=2), node(2, parent_id=1)],
        [node(1), node(2, parent_id=3), node(3, parent_id=4), node(4, parent_id=2)],
    ],
)
def test_constructor_rejects_cycles(nodes: list[Node]) -> None:
    with pytest.raises(TreeCycleError):
        Tree(nodes)


def test_reading() -> None:
    tree, ids = make(BASIC)
    assert tree.note_id == NOTE
    assert ids["A1"] in tree and 99 not in tree
    assert [n.content for n in tree.children()] == ["A", "B", "C"]
    assert [n.content for n in tree.children(ids["A"])] == ["A1", "A2"]
    assert tree.children(ids["B"]) == []
    assert [n.content for n in tree.walk()] == ["A", "A1", "A1a", "A2", "B", "C", "C1"]
    assert [n.content for n in tree.walk(ids["A"])] == ["A1", "A1a", "A2"]
    assert [n.content for n in tree.subtree(ids["A1"])] == ["A1", "A1a"]
    parent = tree.parent(ids["A1a"])
    assert parent is not None and parent.content == "A1"
    assert tree.parent(ids["A"]) is None
    assert tree.is_ancestor(ids["A"], ids["A1a"])
    assert not tree.is_ancestor(ids["A1a"], ids["A"])
    assert not tree.is_ancestor(ids["A"], ids["A"])
    with pytest.raises(TreeError, match="no node 99"):
        tree[99]


def test_forest_round_trip() -> None:
    tree, _ = make(BASIC)
    forest = tree.to_forest()
    assert [t.node.content for t in forest] == ["A", "B", "C"]
    assert [t.node.content for t in forest[0].children] == ["A1", "A2"]
    assert Tree.from_forest(forest) == tree
    leaf = TreeNode(node(1, "only"))
    assert outline(Tree.from_forest([leaf])) == "only"


def test_equality_compares_structure_and_content() -> None:
    tree, ids = make(BASIC)
    same, _ = make(BASIC)
    assert tree == same
    assert tree != indent(tree, ids["B"])
    assert tree != change_type(tree, ids["B"], NodeType.HEADING)
    assert tree != "not a tree"


# Insert


def test_insert_into_empty_tree() -> None:
    tree = insert(Tree(), node(1, "first", parent_id=5, position=3))
    assert outline(tree) == "first"
    assert tree[1].parent_id is None and tree[1].position == 0


def test_insert_defaults_to_last_position() -> None:
    tree, ids = make(BASIC)
    tree = insert(tree, node(50, "A3"), ids["A"])
    tree = insert(tree, node(51, "D"))
    assert outline(tree) == expect("""
        A
          A1
            A1a
          A2
          A3
        B
        C
          C1
        D
    """)


@pytest.mark.parametrize(("index", "order"), [(0, "X A B C"), (1, "A X B C"), (3, "A B C X")])
def test_insert_at_first_middle_and_last_positions(index: int, order: str) -> None:
    tree, _ = make(BASIC)
    tree = insert(tree, node(50, "X"), None, index)
    assert " ".join(n.content for n in tree.children()) == order
    check(tree)


def test_insert_under_a_leaf() -> None:
    tree, ids = make(BASIC)
    tree = insert(tree, node(50, "B1"), ids["B"], 0)
    assert [n.content for n in tree.children(ids["B"])] == ["B1"]
    check(tree)


@pytest.mark.parametrize(
    ("new", "parent_id", "index", "message"),
    [
        (node(1, "dup"), None, None, "already in the tree"),
        (node(50, note_id=NOTE + 1), None, None, "belongs to note"),
        (node(50), 99, None, "no node 99"),
        (node(50), None, -1, "outside"),
        (node(50), None, 4, "outside"),
    ],
)
def test_insert_rejects(new: Node, parent_id: int | None, index: int | None, message: str) -> None:
    tree, _ = make(BASIC)
    with pytest.raises(TreeError, match=message):
        insert(tree, new, parent_id, index)


# Move


def test_move_carries_the_subtree_to_another_parent() -> None:
    tree, ids = make(BASIC)
    tree = move(tree, ids["A1"], ids["C"], 0)
    assert outline(tree) == expect("""
        A
          A2
        B
        C
          A1
            A1a
          C1
    """)


def test_move_to_top_level() -> None:
    tree, ids = make(BASIC)
    tree = move(tree, ids["A1"], None)
    assert outline(tree) == expect("""
        A
          A2
        B
        C
          C1
        A1
          A1a
    """)


@pytest.mark.parametrize(
    ("label", "index", "order"),
    [
        ("A", 2, "B C A"),  # first to last
        ("C", 0, "C A B"),  # last to first
        ("A", 1, "B A C"),
        ("C", 1, "A C B"),
        ("B", 1, "A B C"),  # same place
        ("B", None, "A C B"),
    ],
)
def test_move_within_the_same_parent(label: str, index: int | None, order: str) -> None:
    tree, ids = make(BASIC)
    tree = move(tree, ids[label], None, index)
    assert " ".join(n.content for n in tree.children()) == order
    check(tree)


def test_move_to_the_same_place_gives_an_equal_tree() -> None:
    tree, ids = make(BASIC)
    assert move(tree, ids["A2"], ids["A"], 1) == tree


@pytest.mark.parametrize("target", ["A", "A1", "A1a", "A2"])
def test_move_under_itself_or_a_descendant_is_rejected(target: str) -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeCycleError):
        move(tree, ids["A"], ids[target])


def test_move_rejects_unknown_nodes_and_bad_positions() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError, match="no node 99"):
        move(tree, 99, None)
    with pytest.raises(TreeError, match="no node 99"):
        move(tree, ids["A"], 99)
    # C has one child, so after the move A1 can be at 0 or 1 under C.
    with pytest.raises(TreeError, match="outside"):
        move(tree, ids["A1"], ids["C"], 2)
    # Within the top level (three nodes), A can end up at 0, 1 or 2.
    with pytest.raises(TreeError, match="outside"):
        move(tree, ids["A"], None, 3)


def test_move_many_is_one_change_in_reading_order() -> None:
    tree, ids = make(BASIC)
    tree = move_many(tree, [ids["C1"], ids["B"], ids["A2"]], ids["A1a"])
    assert outline(tree) == expect("""
        A
          A1
            A1a
              A2
              B
              C1
        C
    """)


def test_move_many_carries_selected_descendants_with_their_ancestor() -> None:
    tree, ids = make(BASIC)
    tree = move_many(tree, [ids["A1a"], ids["A"], ids["A2"]], ids["C"], 0)
    assert outline(tree) == expect("""
        B
        C
          A
            A1
              A1a
            A2
          C1
    """)


def test_move_many_index_counts_siblings_left_after_the_move() -> None:
    tree, ids = make(BASIC)
    tree = move_many(tree, [ids["A"], ids["B"]], None, 1)
    assert [n.content for n in tree.children()] == ["C", "A", "B"]
    check(tree)


def test_move_many_rejects_a_target_inside_any_moved_subtree() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeCycleError):
        move_many(tree, [ids["B"], ids["C"]], ids["C1"])


def test_move_many_with_nothing_selected_changes_nothing() -> None:
    tree, _ = make(BASIC)
    assert move_many(tree, [], None) is tree


def test_move_in_a_one_node_tree() -> None:
    tree, ids = make("only")
    assert move(tree, ids["only"], None, 0) == tree
    with pytest.raises(TreeCycleError):
        move(tree, ids["only"], ids["only"])


# Indent and outdent


def test_indent_becomes_last_child_of_previous_sibling_with_its_subtree() -> None:
    tree, ids = make(BASIC)
    tree = indent(tree, ids["C"])
    assert outline(tree) == expect("""
        A
          A1
            A1a
          A2
        B
          C
            C1
    """)
    tree = indent(tree, ids["B"])
    assert outline(tree) == expect("""
        A
          A1
            A1a
          A2
          B
            C
              C1
    """)


@pytest.mark.parametrize("label", ["A", "A1", "A1a", "C1"])
def test_indent_first_child_is_rejected(label: str) -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError, match="no previous sibling"):
        indent(tree, ids[label])


def test_outdent_goes_right_after_its_parent() -> None:
    tree, ids = make(BASIC)
    tree = outdent(tree, ids["A1"])
    assert outline(tree) == expect("""
        A
          A2
        A1
          A1a
        B
        C
          C1
    """)


def test_outdent_last_child_and_deep_child() -> None:
    tree, ids = make(BASIC)
    tree = outdent(tree, ids["C1"])
    tree = outdent(tree, ids["A1a"])
    assert outline(tree) == expect("""
        A
          A1
          A1a
          A2
        B
        C
        C1
    """)


def test_outdent_rejects_top_level_nodes() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError, match="top level"):
        outdent(tree, ids["B"])


def test_indent_then_outdent_restores_the_tree() -> None:
    tree, ids = make(BASIC)
    assert outdent(indent(tree, ids["B"]), ids["B"]) == tree


# Remove line and drop block


def test_remove_line_promotes_children_into_its_place() -> None:
    tree, ids = make(BASIC)
    tree = remove_line(tree, ids["A"])
    assert outline(tree) == expect("""
        A1
          A1a
        A2
        B
        C
          C1
    """)
    assert ids["A"] not in tree


def test_remove_line_of_a_leaf_at_first_and_last_positions() -> None:
    tree, ids = make(BASIC)
    tree = remove_line(tree, ids["A1a"])
    tree = remove_line(tree, ids["C"])  # last top-level node, with a child
    assert outline(tree) == expect("""
        A
          A1
          A2
        B
        C1
    """)


def test_remove_line_of_the_only_node_leaves_an_empty_tree() -> None:
    tree, ids = make("only")
    tree = remove_line(tree, ids["only"])
    assert len(tree) == 0 and tree == Tree()


def test_drop_block_deletes_the_subtree() -> None:
    tree, ids = make(BASIC)
    tree = drop_block(tree, ids["A"])
    assert outline(tree) == expect("""
        B
        C
          C1
    """)
    assert not {ids["A"], ids["A1"], ids["A1a"], ids["A2"]} & {n.id for n in tree.walk()}
    assert len(tree) == 3


def test_drop_block_first_and_last_children() -> None:
    tree, ids = make(BASIC)
    tree = drop_block(tree, ids["A1"])
    tree = drop_block(tree, ids["C1"])
    assert outline(tree) == expect("""
        A
          A2
        B
        C
    """)
    assert tree[ids["A2"]].position == 0


def test_drop_every_block_leaves_an_empty_tree() -> None:
    tree, ids = make(BASIC)
    for label in "ABC":
        tree = drop_block(tree, ids[label])
    assert tree == Tree()
    assert tree.children() == []


@pytest.mark.parametrize("operation", [remove_line, drop_block, indent, outdent])
def test_operations_on_an_unknown_node(operation: Callable[[Tree, int], Tree]) -> None:
    with pytest.raises(TreeError, match="no node 99"):
        operation(Tree(), 99)


# Change type


def test_change_type_keeps_place_and_children() -> None:
    tree, ids = make(BASIC)
    changed = change_type(tree, ids["A"], NodeType.CHAPTER)
    assert changed[ids["A"]].type == NodeType.CHAPTER
    assert outline(changed) == outline(tree)
    assert change_type(tree, ids["A"], NodeType.LINE) is tree


def test_change_type_away_from_image_drops_the_file() -> None:
    picture = node(1, "Figure 1: memory", type_=NodeType.IMAGE, image_path="img/1.png")
    tree = Tree([picture])
    as_line = change_type(tree, 1, NodeType.LINE)
    assert as_line[1].image_path is None
    assert as_line[1].content == "Figure 1: memory"
    assert change_type(tree, 1, NodeType.IMAGE)[1].image_path == "img/1.png"


# Every operation


OPERATIONS: list[tuple[str, Callable[[Tree, dict[str, int]], Tree]]] = [
    ("insert", lambda t, ids: insert(t, node(50, "X"), ids["A"], 1)),
    ("move", lambda t, ids: move(t, ids["A"], ids["C1"])),
    ("move_many", lambda t, ids: move_many(t, [ids["A1"], ids["C"]], ids["B"])),
    ("indent", lambda t, ids: indent(t, ids["A2"])),
    ("outdent", lambda t, ids: outdent(t, ids["A1"])),
    ("remove_line", lambda t, ids: remove_line(t, ids["A1"])),
    ("drop_block", lambda t, ids: drop_block(t, ids["A1"])),
    ("change_type", lambda t, ids: change_type(t, ids["A1"], NodeType.HEADING)),
    ("set_content", lambda t, ids: set_content(t, ids["A1"], "new text")),
    ("set_style", lambda t, ids: set_style(t, ids["A1"], Style(size="large", colour="red"))),
]


def test_set_content_and_style_change_only_that_node() -> None:
    tree, ids = make(BASIC)
    texted = set_content(tree, ids["A1"], "Alpha one")
    assert texted[ids["A1"]] == replace(tree[ids["A1"]], content="Alpha one")
    styled = set_style(texted, ids["A1"], Style(colour="red"))
    assert styled[ids["A1"]].style == Style(colour="red")
    assert styled[ids["A1"]].content == "Alpha one"
    assert diff(tree, styled).keys() == {ids["A1"]}
    assert outline(styled) == outline(tree).replace("A1\n", "Alpha one\n")


def test_set_content_and_style_to_the_same_value_return_the_same_tree() -> None:
    tree, ids = make(BASIC)
    assert set_content(tree, ids["A1"], "A1") is tree
    assert set_style(tree, ids["A1"], Style()) is tree
    with pytest.raises(TreeError):
        set_content(tree, 99, "x")


@pytest.mark.parametrize(("name", "operation"), OPERATIONS, ids=[n for n, _ in OPERATIONS])
def test_diff_and_patch_turn_one_tree_into_the_other(
    name: str, operation: Callable[[Tree, dict[str, int]], Tree]
) -> None:
    tree, ids = make(BASIC)
    after = operation(tree, ids)
    assert patch(tree, diff(tree, after)) == after
    assert patch(after, diff(after, tree)) == tree
    assert diff(tree, tree) == {}
    assert patch(tree, {}) is tree


def test_diff_lists_deleted_nodes_as_none() -> None:
    tree, ids = make(BASIC)
    after = drop_block(tree, ids["A1"])
    changes = diff(tree, after)
    assert changes[ids["A1"]] is None
    assert changes[ids["A1a"]] is None
    assert changes[ids["A2"]] == after[ids["A2"]]  # moved up to position 0


def test_patch_rejects_changes_that_break_the_tree() -> None:
    tree, ids = make(BASIC)
    with pytest.raises(TreeError):
        patch(tree, {ids["A"]: None})  # A's children would lose their parent


@pytest.mark.parametrize(("name", "operation"), OPERATIONS, ids=[n for n, _ in OPERATIONS])
def test_operations_leave_the_input_tree_unchanged(
    name: str, operation: Callable[[Tree, dict[str, int]], Tree]
) -> None:
    tree, ids = make(BASIC)
    before = outline(tree)
    before_nodes = list(tree.walk())
    after = operation(tree, ids)
    check(after)
    assert after != tree
    assert outline(tree) == before
    assert list(tree.walk()) == before_nodes


def test_failed_operations_leave_the_tree_unchanged() -> None:
    tree, ids = make(BASIC)
    before = list(tree.walk())
    with pytest.raises(TreeCycleError):
        move_many(tree, [ids["B"], ids["A"]], ids["A2"])
    with pytest.raises(TreeError):
        move(tree, ids["A"], ids["B"], 5)
    assert list(tree.walk()) == before


def test_random_operations_keep_the_tree_consistent() -> None:
    rng = random.Random(1234)
    tree, _ = make(BASIC)
    next_id = 100
    for _ in range(2000):
        ids = [n.id for n in tree.walk()]
        if not ids or rng.random() < 0.2:
            parent_id = rng.choice([None, *ids])
            size = len(tree.children(parent_id))
            tree = insert(tree, node(next_id, str(next_id)), parent_id, rng.randint(0, size))
            next_id += 1
            continue
        target = rng.choice(ids)
        action = rng.randrange(6)
        try:
            if action == 0:
                parent_id = rng.choice([None, *ids])
                tree = move(tree, target, parent_id)
            elif action == 1:
                tree = move_many(tree, rng.sample(ids, min(3, len(ids))), rng.choice([None, *ids]))
            elif action == 2:
                tree = indent(tree, target)
            elif action == 3:
                tree = outdent(tree, target)
            elif action == 4:
                tree = remove_line(tree, target)
            else:
                tree = drop_block(tree, target) if rng.random() < 0.3 else tree
        except TreeCycleError:
            assert action in (0, 1)
        except TreeError:
            assert action in (2, 3)
        check(tree)
        assert Tree(replace(n, position=n.position * 3) for n in tree.walk()) == tree
