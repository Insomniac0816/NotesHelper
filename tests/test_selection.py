"""Multi-select (task 4.3), without Qt."""

from __future__ import annotations

from notes_helper.core import toolbar
from notes_helper.core.history import EditSession
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.selection import Selection, for_moves, for_text
from notes_helper.core.tree import Tree


def _node(node_id: int, parent: int | None, position: int) -> Node:
    return Node(
        id=node_id,
        note_id=1,
        parent_id=parent,
        position=position,
        type=NodeType.LINE,
        content=f"n{node_id}",
        style=Style(),
        source_page=1,
        image_path=None,
    )


def _tree() -> Tree:
    """1 > (2 > (3, 4), 5); 6."""
    shape = [(1, None, 0), (2, 1, 0), (3, 2, 0), (4, 2, 1), (5, 1, 1), (6, None, 1)]
    return Tree([_node(*s) for s in shape])


def test_click_selects_one() -> None:
    s = Selection()
    s.click(3)
    s.click(5)
    assert s.ids == {5} and s.anchor == 5


def test_ctrl_click_adds_and_removes() -> None:
    s = Selection()
    s.click(1)
    s.toggle(4)
    assert s.ids == {1, 4}
    s.toggle(1)
    assert s.ids == {4}


def test_range_follows_visual_order_not_ids() -> None:
    order = [6, 2, 9, 1, 5]  # as shown on screen
    s = Selection()
    s.click(2)
    s.extend(order, 5)
    assert s.ids == {2, 9, 1, 5}
    s.extend(order, 6)  # the anchor stays at 2: upwards now
    assert s.ids == {6, 2}


def test_range_without_anchor_is_a_click() -> None:
    s = Selection()
    s.extend([1, 2, 3], 2)
    assert s.ids == {2} and s.anchor == 2


def test_ctrl_then_shift_extends_from_last_clicked() -> None:
    s = Selection()
    s.click(1)
    s.toggle(3)
    s.extend([1, 2, 3, 4, 5], 5)
    assert s.ids == {3, 4, 5}


def test_clear_and_retain() -> None:
    s = Selection()
    s.click(1)
    s.toggle(2)
    s.retain([1, 3])
    assert s.ids == {1} and s.anchor is None
    s.clear()
    assert len(s) == 0


def test_parent_selects_children_for_moves_not_text() -> None:
    tree = _tree()
    assert for_moves(tree, {2}) == [2, 3, 4]
    assert for_text(tree, {2}) == [2]
    assert for_moves(tree, {5, 2, 99}) == [2, 3, 4, 5]


def test_text_edit_on_parent_leaves_children() -> None:
    session = EditSession(_tree(), title="T", note_id=1)
    session.push_all(
        "Change colour", toolbar.set_colour(session.tree, for_text(session.tree, {2}), "red")
    )
    assert session.tree[2].style.colour == "red"
    assert session.tree[3].style.colour is None


def test_move_on_parent_carries_children() -> None:
    session = EditSession(_tree(), title="T", note_id=1)
    session.push_all("Indent", toolbar.indent(session.tree, for_moves(session.tree, {5})))
    assert session.tree[5].parent_id == 2
    session.push_all("Drop", toolbar.drop_blocks(session.tree, for_moves(session.tree, {2})))
    assert all(i not in session.tree for i in (2, 3, 4, 5))
