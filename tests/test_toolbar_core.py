"""Toolbar edits on a selection and pasted-picture files (task 4.2), without Qt."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from notes_helper.core import toolbar
from notes_helper.core.history import EditSession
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
