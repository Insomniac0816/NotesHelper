"""Toolbar edits on a selection and pasted-picture files (task 4.2), without Qt."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from notes_helper.core import toolbar
from notes_helper.core.history import EditSession, Move
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree, TreeError


def _node(node_id: int, parent: int | None, position: int, type: NodeType = NodeType.LINE) -> Node:
    return Node(
        id=node_id,
        note_id=1,
        parent_id=parent,
        position=position,
        type=type,
        content=f"n{node_id}",
        style=Style(),
        source_page=1,
        image_path=f"notes/1/images/p{node_id}.png" if type is NodeType.IMAGE else None,
    )


def _tree() -> Tree:
    """1 heading > (2 block > (3, 4), 5); 6 image."""
    return Tree(
        [
            _node(1, None, 0, NodeType.HEADING),
            _node(2, 1, 0, NodeType.BLOCK),
            _node(3, 2, 0),
            _node(4, 2, 1),
            _node(5, 1, 1),
            _node(6, None, 1, NodeType.IMAGE),
        ]
    )


def _session() -> EditSession:
    return EditSession(_tree(), title="T", note_id=1)


def test_outermost_skips_descendants_and_missing_ids() -> None:
    tree = _tree()
    assert toolbar.outermost(tree, {4, 2, 3, 99}) == [2]
    assert toolbar.in_order(tree, {5, 3, 99}) == [3, 5]


def test_type_size_and_colour_on_a_selection_are_one_undo_step() -> None:
    session = _session()
    session.push_all("Change type", toolbar.set_type(session.tree, [3, 4, 6], NodeType.HEADING))
    assert session.tree[3].type is NodeType.HEADING and session.tree[4].type is NodeType.HEADING
    assert session.tree[6].type is NodeType.IMAGE  # pictures keep their type
    session.history.undo()
    assert session.tree == _tree()

    session.push_all("Change size", toolbar.set_size(session.tree, [3, 4], "huge"))
    session.push_all("Change colour", toolbar.set_colour(session.tree, [3], "red"))
    assert session.tree[3].style == Style(size="huge", colour="red")
    assert session.tree[4].style == Style(size="huge")
    session.push_all("Change colour", toolbar.set_colour(session.tree, [3], None))
    assert session.tree[3].style == Style(size="huge")
    session.history.undo()
    session.history.undo()
    session.history.undo()
    assert session.tree == _tree() and not session.history.can_undo


def test_indent_and_outdent_carry_the_subtree() -> None:
    session = _session()
    session.push_all("Indent", toolbar.indent(session.tree, [5]))
    assert session.tree[5].parent_id == 2
    session.push_all("Outdent", toolbar.outdent(session.tree, [2]))
    assert session.tree[2].parent_id is None
    assert [n.id for n in session.tree.subtree(2)] == [2, 3, 4, 5]
    session.history.undo()
    session.history.undo()
    assert session.tree == _tree()


def test_a_selection_edit_that_fails_changes_nothing() -> None:
    session = _session()
    with pytest.raises(TreeError):
        session.push_all("Indent", toolbar.indent(session.tree, [1, 3]))  # 1 has no sibling above
    assert session.tree == _tree() and not session.history.can_undo


def test_remove_line_promotes_children_and_drop_block_takes_the_subtree() -> None:
    session = _session()
    session.push_all("Remove line", toolbar.remove_lines(session.tree, [2]))
    assert 2 not in session.tree and session.tree[3].parent_id == 1
    session.history.undo()
    session.push_all("Drop block", toolbar.drop_blocks(session.tree, [2, 3]))
    assert not {2, 3, 4} & {n.id for n in session.tree.walk()}
    session.history.undo()
    assert session.tree == _tree()


def test_insert_goes_after_the_last_selected_node_and_its_subtree() -> None:
    tree = _tree()
    after = toolbar.last_selected(tree, {3, 2})
    assert after == 3
    command = toolbar.new_node(tree, 2, -1, NodeType.HEADING)
    new = command.apply(tree)
    assert new[-1].parent_id == 1 and new[-1].position == 1 and new[-1].content == ""
    assert new[-1].source_page is None
    assert toolbar.last_selected(tree, ()) is None


# Pasted pictures


def test_picture_goes_inside_a_block_or_parent_as_its_last_child() -> None:
    """Task 6.13: a block or any row with children takes the picture as last child."""
    tree = _tree()
    assert toolbar.picture_place(tree, 2) == (2, None)  # a block with children
    assert toolbar.picture_place(tree, 1) == (1, None)  # a heading with children
    empty = Tree([*tree.walk(), _node(7, None, 2, NodeType.BLOCK)])
    assert toolbar.picture_place(empty, 7) == (7, None)  # a block, even with none yet

    new = toolbar.new_picture(tree, 2, -1, "notes/1/images/x.png").apply(tree)
    assert [n.id for n in new.children(2)] == [3, 4, -1]
    picture = new[-1]
    assert picture.type is NodeType.IMAGE and picture.content == ""
    assert picture.image_path == "notes/1/images/x.png" and picture.source_page is None


def test_picture_after_a_plain_row_is_its_next_sibling() -> None:
    tree = _tree()
    assert toolbar.picture_place(tree, 3) == (2, 1)
    assert toolbar.picture_place(tree, 6) == (None, 2)  # a picture never takes children
    new = toolbar.new_picture(tree, 3, -1, "notes/1/images/x.png").apply(tree)
    assert [n.id for n in new.children(2)] == [3, -1, 4]


def test_picture_on_the_hoisted_row_stays_inside_it() -> None:
    tree = Tree([*_tree().walk(), _node(7, None, 2)])  # a plain line, hoisted
    assert toolbar.picture_place(tree, 7) == (None, 3)
    assert toolbar.picture_place(tree, 7, hoist=7) == (7, None)


def test_a_picture_command_is_one_undo_step() -> None:
    session = _session()
    before = session.tree
    session.push(toolbar.new_picture(session.tree, 2, -1, "notes/1/images/x.png"))
    assert session.history.undo_label == "Paste picture"
    session.history.undo()
    assert session.tree == before


def test_pasted_picture_lives_exactly_as_long_as_its_node(tmp_path: Path) -> None:
    session = _session()
    pictures = toolbar.PastedPictures(tmp_path, 1)
    picture = pictures.new(b"\x89PNG data")
    assert picture.stored.startswith("notes/1/images/pasted-")
    path = pictures.path(picture.stored)
    session.push(
        toolbar.new_node(
            session.tree, 3, session.new_id(), NodeType.IMAGE, image_path=picture.stored
        )
    )
    assert not session.history.can_redo
    pictures.sync(session.tree)
    assert path.read_bytes() == b"\x89PNG data"

    session.history.undo()
    pictures.sync(session.tree)
    assert not path.exists()
    session.history.redo()
    pictures.sync(session.tree)
    assert path.read_bytes() == b"\x89PNG data"

    # Cancel goes back to the snapshot: the pasted file goes, the importer's stay.
    imported = tmp_path / "notes/1/images/p6.png"
    imported.parent.mkdir(parents=True, exist_ok=True)
    imported.write_bytes(b"imported")
    pictures.sync(session.snapshot)
    assert not path.exists() and imported.exists()


def test_saved_pictures_are_no_longer_tracked(tmp_path: Path) -> None:
    session = _session()
    pictures = toolbar.PastedPictures(tmp_path, 1)
    picture = pictures.new(b"png")
    session.push(toolbar.new_node(session.tree, 3, -9, NodeType.IMAGE, image_path=picture.stored))
    pictures.sync(session.tree)
    pictures.forget()
    pictures.sync(session.snapshot)
    assert pictures.path(picture.stored).exists()


def test_resuming_a_draft_adopts_its_pasted_pictures(tmp_path: Path) -> None:
    saved = _tree()
    pictures = toolbar.PastedPictures(tmp_path, 1)
    picture = pictures.new(b"png")
    draft = toolbar.new_node(saved, 3, -1, NodeType.IMAGE, image_path=picture.stored).apply(saved)
    pictures.sync(draft)

    again = toolbar.PastedPictures(tmp_path, 1)
    again.adopt(draft, saved)
    assert again.stored == {picture.stored}  # p6.png came from the import: not adopted
    again.sync(saved)
    assert not again.path(picture.stored).exists()


def test_size_scale() -> None:
    assert toolbar.size_scale(None) == 1.0
    assert (
        toolbar.size_scale("small") < 1 < toolbar.size_scale("large") < toolbar.size_scale("huge")
    )


# Move under... (task 4.4)


def _ids(targets: list[toolbar.MoveTarget]) -> list[int]:
    return [t.node_id for t in targets]


def test_move_targets_hide_the_selection_its_subtrees_and_pictures() -> None:
    tree = _tree()
    assert _ids(toolbar.move_targets(tree, {2})) == [1, 5]  # not 2, 3, 4 (cycle) or 6
    assert _ids(toolbar.move_targets(tree, {3, 5})) == [1, 2, 4]
    assert toolbar.move_targets(tree, set()) == []
    assert toolbar.move_targets(tree, {99}) == []


def test_move_targets_carry_depth_type_and_one_line_text() -> None:
    tree = Tree([*_tree().nodes(), replace(_node(7, None, 2), content="  two\nlines ")])
    tree = Tree([*tree.nodes(), replace(_node(8, None, 3), content="")])
    by_id = {t.node_id: t for t in toolbar.move_targets(tree, {6})}
    assert (by_id[1].depth, by_id[2].depth, by_id[3].depth) == (0, 1, 2)
    assert by_id[2].type is NodeType.BLOCK
    assert by_id[7].text == "two lines"
    assert by_id[8].text == toolbar.EMPTY_TARGET_TEXT


def test_filter_targets_matches_every_word_ignoring_case() -> None:
    tree = Tree([*_tree().nodes(), replace(_node(7, None, 2), content="Cache Memory levels")])
    targets = toolbar.move_targets(tree, {6})
    assert _ids(toolbar.filter_targets(targets, "  memory CACHE ")) == [7]
    assert _ids(toolbar.filter_targets(targets, "")) == _ids(targets)
    assert toolbar.filter_targets(targets, "nothing like it") == []


def test_move_under_keeps_order_and_is_one_undo_step() -> None:
    session = _session()
    # Selected out of order, with 4 inside selected 2: 2 carries 4, 6 follows 2.
    commands = toolbar.move_under(session.tree, [6, 4, 2], 5)
    assert len(commands) == 1
    session.push_all("Move under", commands)
    tree = session.tree
    assert [n.id for n in tree.children(5)] == [2, 6]
    assert [n.id for n in tree.children(2)] == [3, 4]  # the subtree came along
    assert session.history.undo_label == "Move under"
    session.history.undo()
    assert session.tree == _tree()
    session.history.redo()
    assert session.tree == tree


def test_move_under_goes_after_the_parents_children() -> None:
    session = _session()
    session.push_all("Move under", toolbar.move_under(session.tree, [5], 2))
    assert [n.id for n in session.tree.children(2)] == [3, 4, 5]


def test_move_under_refuses_a_parent_that_is_not_a_target() -> None:
    tree = _tree()
    assert toolbar.move_under(tree, [2], 3) == []  # under its own child
    assert toolbar.move_under(tree, [2], 2) == []  # under itself
    assert toolbar.move_under(tree, [3], 6) == []  # under a picture
    assert toolbar.move_under(tree, [3], 99) == []
    assert toolbar.move_under(tree, [], 1) == []


# Drag to reorder (task 4.5)

BEFORE, AFTER, INSIDE = toolbar.DropPlace.BEFORE, toolbar.DropPlace.AFTER, toolbar.DropPlace.INSIDE


def _kids(tree: Tree, parent: int | None) -> list[int]:
    return [n.id for n in tree.children(parent)]


def test_drop_before_after_and_inside_carry_the_subtree() -> None:
    tree = _tree()
    assert toolbar.drop_spot(tree, [5], 2, BEFORE) == (1, 0)
    assert toolbar.drop_spot(tree, [2], 5, AFTER) == (1, 1)
    assert toolbar.drop_spot(tree, [6], 2, INSIDE) == (2, 2)

    session = _session()
    session.push_all("Move", toolbar.drop(session.tree, [2], 6, AFTER))
    assert _kids(session.tree, None) == [1, 6, 2]
    assert _kids(session.tree, 2) == [3, 4]  # the subtree came along

    session = _session()
    session.push_all("Move", toolbar.drop(session.tree, [6], 3, BEFORE))
    assert _kids(session.tree, 2) == [6, 3, 4]


def test_a_dragged_selection_lands_in_reading_order_as_one_undo_step() -> None:
    session = _session()
    # Picked out of order, 4 inside selected 2: 2 carries 4, then 6 follows.
    commands = toolbar.drop(session.tree, [6, 4, 2], 5, AFTER)
    assert len(commands) == 1
    session.push_all("Move", commands)
    assert _kids(session.tree, 1) == [5, 2, 6]
    assert _kids(session.tree, 2) == [3, 4]
    assert session.history.undo_label == "Move"
    session.history.undo()
    assert session.tree == _tree()


def test_invalid_drops_are_refused_with_no_change() -> None:
    tree = _tree()
    assert toolbar.drop(tree, [2], 2, INSIDE) == []  # onto itself
    assert toolbar.drop(tree, [1], 3, BEFORE) == []  # into its own subtree
    assert toolbar.drop(tree, [1], 4, INSIDE) == []
    assert toolbar.drop(tree, [3], 6, INSIDE) == []  # under a picture
    assert toolbar.drop(tree, [3], 99, BEFORE) == []  # gone
    assert toolbar.drop(tree, [], 3, BEFORE) == []  # nothing to move
    # Where it already is: before the next sibling, after the one above, last child.
    assert toolbar.drop(tree, [3], 4, BEFORE) == []
    assert toolbar.drop(tree, [4], 3, AFTER) == []
    assert toolbar.drop(tree, [4], 2, INSIDE) == []
    assert toolbar.drop(tree, [3, 4], 2, INSIDE) == []


def test_drop_under_a_picture_child_is_refused() -> None:
    tree = Tree([*_tree().nodes(), _node(7, 6, 0)])
    assert toolbar.drop(tree, [3], 7, BEFORE) == []
    assert toolbar.drop(tree, [7], 3, BEFORE) != []  # out from under it is fine


def test_move_up_and_down_swap_with_a_sibling() -> None:
    session = _session()
    session.push_all("Move down", toolbar.move_down(session.tree, [3]))
    assert _kids(session.tree, 2) == [4, 3]
    session.push_all("Move up", toolbar.move_up(session.tree, [3]))
    assert _kids(session.tree, 2) == [3, 4]
    # Blocks move with their subtree; the first sibling cannot go up.
    session.push_all("Move up", toolbar.move_up(session.tree, [5]))
    assert _kids(session.tree, 1) == [5, 2]
    assert _kids(session.tree, 2) == [3, 4]
    assert toolbar.move_up(session.tree, [5]) == []
    assert toolbar.move_down(session.tree, [6]) == []
    assert toolbar.move_up(session.tree, []) == []


def test_move_up_a_selection_is_one_step_and_stops_as_a_group() -> None:
    tree = Tree([_node(i, None, i) for i in range(5)])
    session = EditSession(tree, title="T", note_id=1)
    session.push_all("Move up", toolbar.move_up(session.tree, [2, 4]))
    assert _kids(session.tree, None) == [0, 2, 1, 4, 3]
    session.push_all("Move up", toolbar.move_up(session.tree, [2, 4]))
    assert _kids(session.tree, None) == [2, 0, 4, 1, 3]
    # 2 is first, so it stays, and 0 right below it stays too; the same going down.
    assert toolbar.move_up(session.tree, [2, 0]) == []
    assert toolbar.move_down(session.tree, [1, 3]) == []
    assert toolbar.move_up(session.tree, [2, 1]) == [Move(1, None, 2, label="Move up")]
    session.history.undo()
    session.history.undo()
    assert session.tree == tree


# Drop levels (task 6.7): the drop line's indent is where the rows land

DropLevel = toolbar.DropLevel


def test_levels_in_a_gap_run_from_the_next_row_to_a_child_of_the_row_above() -> None:
    tree = _tree()  # 1 heading > (2 block > (3, 4), 5); 6 image
    # Below 4, above 5: inside 4, after 4, after 2 (= before 5).
    assert toolbar.drop_levels(tree, 4, 5) == [
        DropLevel(1, 2, AFTER),
        DropLevel(2, 4, AFTER),
        DropLevel(3, 4, INSIDE),
    ]
    # Below an open parent the deepest level is before its first child, and no
    # shallower level would keep the next row where it is.
    assert toolbar.drop_levels(tree, 2, 3) == [DropLevel(2, 3, BEFORE)]
    # At the end of the page every level down to the top one.
    assert [level.depth for level in toolbar.drop_levels(tree, 5, None)] == [0, 1, 2]
    # A picture takes no children; the top of the page is before the first row.
    assert toolbar.drop_levels(tree, 6, None) == [DropLevel(0, 6, AFTER)]
    assert toolbar.drop_levels(tree, None, 1) == [DropLevel(0, 1, BEFORE)]
    assert toolbar.drop_levels(tree, None, None) == []
    assert toolbar.drop_levels(tree, 99, None) == []


def test_levels_stay_inside_a_hoisted_node() -> None:
    tree = _tree()
    assert [level.depth for level in toolbar.drop_levels(tree, 4, None, hoist=2)] == [2, 3]
    assert toolbar.drop_levels(tree, None, 2, hoist=2) == []  # above it: outside
    assert toolbar.drop_levels(tree, 2, None, hoist=2) == [DropLevel(2, 2, INSIDE)]


def _reading(tree: Tree) -> list[int]:
    return [n.id for n in tree.walk()]


def test_every_level_lands_at_its_depth_right_after_the_row_above() -> None:
    # 1 > (2 > (3 > 4), 5), 6 > 7, 8 image, 9: every gap, every level, each row dragged.
    tree = Tree(
        [
            _node(1, None, 0, NodeType.HEADING),
            _node(2, 1, 0, NodeType.BLOCK),
            _node(3, 2, 0),
            _node(4, 3, 0),
            _node(5, 1, 1),
            _node(6, None, 1, NodeType.BLOCK),
            _node(7, 6, 0),
            _node(8, None, 2, NodeType.IMAGE),
            _node(9, None, 3),
        ]
    )
    checked = 0
    for dragged in _reading(tree):
        moving = {n.id for n in tree.subtree(dragged)}
        rows = [i for i in _reading(tree) if i not in moving]
        for k in range(len(rows) + 1):
            above = rows[k - 1] if k else None
            below = rows[k] if k < len(rows) else None
            for level in toolbar.drop_levels(tree, above, below):
                commands = toolbar.drop(tree, [dragged], level.target_id, level.place)
                if not commands:  # where it already is
                    assert toolbar.drop_spot(tree, [dragged], level.target_id, level.place) is None
                    continue
                session = EditSession(tree, title="T", note_id=1)
                session.push_all("Move", commands)
                moved = session.tree
                assert toolbar.node_depth(moved, dragged) == level.depth
                order = [i for i in _reading(moved) if i not in moving - {dragged}]
                assert order.index(dragged) == k  # between above and below, as the line
                checked += 1
    assert checked > 40
