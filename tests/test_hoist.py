"""Hoisting (task 6.2): the pure rules in ``core.hoist``."""

from __future__ import annotations

from notes_helper.core import tree as ops
from notes_helper.core.hoist import (
    branch_forest,
    fallback,
    find,
    in_branch,
    keeps_branch,
    path_to,
)
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree


def _node(id_: int, parent: int | None, position: int, text: str = "") -> Node:
    return Node(
        id=id_,
        note_id=1,
        parent_id=parent,
        position=position,
        type=NodeType.LINE,
        content=text or f"n{id_}",
        style=Style(),
        source_page=None,
        image_path=None,
    )


# 1
# ├─ 2
# │  ├─ 3
# │  │  └─ 5
# │  └─ 4
# └─ 6
# 7
TREE = Tree(
    [
        _node(1, None, 0),
        _node(2, 1, 0),
        _node(3, 2, 0),
        _node(5, 3, 0),
        _node(4, 2, 1),
        _node(6, 1, 1),
        _node(7, None, 1),
    ]
)


def test_branch_forest_is_the_root_alone_or_everything() -> None:
    forest = TREE.to_forest()
    (shown,) = branch_forest(forest, 2)
    assert shown.node.id == 2
    assert [item.node.id for item in shown.walk()] == [2, 3, 5, 4]
    assert branch_forest(forest, None) is forest
    assert branch_forest(forest, 99) is forest  # gone: the whole note
    assert find(forest, 5) is not None and find(forest, 99) is None


def test_path_runs_from_the_top_to_the_root() -> None:
    forest = TREE.to_forest()
    assert [n.id for n in path_to(forest, 5)] == [1, 2, 3, 5]
    assert [n.id for n in path_to(forest, 7)] == [7]
    assert path_to(forest, 99) == []


def test_fallback_is_the_nearest_ancestor_still_there() -> None:
    assert fallback([1, 2, 3], {1, 2}) == 2
    assert fallback([1, 2, 3], {1}) == 1
    assert fallback([1, 2, 3], set()) is None
    assert fallback([], {1}) is None


def test_in_branch() -> None:
    assert in_branch(TREE, 2, 2) and in_branch(TREE, 2, 5)
    assert not in_branch(TREE, 2, 6) and not in_branch(TREE, 2, 1)
    assert not in_branch(TREE, 2, 99)


def test_outdenting_the_roots_children_past_it_is_refused() -> None:
    assert not keeps_branch(TREE, ops.outdent(TREE, 3), 2)  # 3 would sit beside 2
    assert keeps_branch(TREE, ops.outdent(TREE, 5), 2)  # 5 moves up, still inside
    assert keeps_branch(TREE, ops.outdent(TREE, 3), None)  # not hoisted: anything goes


def test_moving_inside_the_branch_or_outside_it_is_fine() -> None:
    assert keeps_branch(TREE, ops.move(TREE, 4, 3, 0), 2)  # inside the branch
    assert keeps_branch(TREE, ops.move(TREE, 7, 1, 0), 2)  # a node outside, elsewhere
    assert keeps_branch(TREE, ops.move(TREE, 6, 2, 0), 2)  # a node coming in
    assert keeps_branch(TREE, ops.move(TREE, 2, None, 0), 2)  # the root itself may move
    assert not keeps_branch(TREE, ops.move(TREE, 4, 1, 0), 2)  # out of the branch


def test_a_new_node_must_land_in_the_branch() -> None:
    assert not keeps_branch(TREE, ops.split(TREE, 2, 1, -1), 2)  # a sibling of the root
    assert keeps_branch(TREE, ops.split(TREE, 3, 1, -1), 2)  # a sibling inside


def test_deleting_the_root_is_allowed() -> None:
    assert keeps_branch(TREE, ops.drop_block(TREE, 2), 2)
    assert keeps_branch(TREE, ops.remove_line(TREE, 2), 2)
