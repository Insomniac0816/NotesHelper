"""Copy, cut and paste of rows: the core (task 6.5).

``insert_tree`` adds pasted subtrees in one change; ``core.clipboard`` copies the selected
subtrees with their pictures' bytes, writes them as JSON and plain text, and builds the
nodes to paste: new ids, ``source_page`` kept in the same note only, and a cut pasted
back into its note kept as a move.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from notes_helper.core import clipboard
from notes_helper.core.history import EditSession, InsertTree
from notes_helper.core.marks import Format, Mark, Marks
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree, TreeError, drop_block, insert_tree

NOTE = 7
OTHER = 8


def _node(
    id_: int,
    parent: int | None,
    position: int,
    content: str,
    type_: NodeType = NodeType.LINE,
    *,
    note: int = NOTE,
    page: int | None = 3,
    style: Style = Style(),  # noqa: B008 (frozen)
    marks: Marks = (),
    image_path: str | None = None,
) -> Node:
    return Node(
        id=id_,
        note_id=note,
        parent_id=parent,
        position=position,
        type=type_,
        content=content,
        style=style,
        source_page=page,
        image_path=image_path,
        marks=marks,
    )


def _tree() -> Tree:
    """Heading 1 > Block 2 > (Line 3 > Line 4, Picture 5); Block 6."""
    return Tree(
        [
            _node(1, None, 0, "Heading", NodeType.HEADING),
            _node(
                2,
                1,
                0,
                "Location",
                NodeType.BLOCK,
                style=Style(size="large", colour="red"),
                marks=(Mark(0, 3, Format.BOLD),),
            ),
            _node(3, 2, 0, "Refers to\nmemory"),
            _node(4, 3, 0, "Registers"),
            _node(5, 2, 1, "", NodeType.IMAGE, image_path="notes/7/images/a.png"),
            _node(6, None, 1, "Capacity", NodeType.BLOCK, page=5),
        ]
    )


def _read(stored: str) -> bytes | None:
    return b"PNG:" + stored.encode()


def _counter(start: int = -1) -> Callable[[], int]:
    next_id = [start]

    def new_id() -> int:
        value = next_id[0]
        next_id[0] -= 1
        return value

    return new_id


# insert_tree


def test_insert_tree_adds_subtrees_in_order_after_the_index() -> None:
    tree = _tree()
    nodes = [
        _node(-1, 99, 5, "A"),  # a root: its parent and position are ignored
        _node(-2, -1, 9, "A1"),
        _node(-3, -2, 0, "A1a"),
        _node(-4, -1, 0, "A2"),
        _node(-5, None, 0, "B"),
    ]
    out = insert_tree(tree, nodes, 1, 1)
    assert [n.content for n in out.children(1)] == ["Location", "A", "B"]
    assert [n.content for n in out.children(-1)] == ["A1", "A2"]
    assert [n.content for n in out.children(-2)] == ["A1a"]
    assert out[-1].parent_id == 1 and out[-5].parent_id == 1
    assert [n.position for n in out.children(-1)] == [0, 1]
    assert len(out) == len(tree) + 5
    assert tree == _tree()  # unchanged


def test_insert_tree_refuses_ids_in_use_or_another_note() -> None:
    tree = _tree()
    with pytest.raises(TreeError):
        insert_tree(tree, [_node(3, None, 0, "again")])
    with pytest.raises(TreeError):
        insert_tree(tree, [_node(-1, None, 0, "x"), _node(-1, -1, 0, "twice")])
    with pytest.raises(TreeError):
        insert_tree(tree, [_node(-1, None, 0, "x", note=OTHER)])
    with pytest.raises(TreeError):
        insert_tree(tree, [_node(-1, None, 0, "x")], 42)
    assert insert_tree(tree, []) is tree


def test_insert_tree_is_one_undo_step() -> None:
    session = EditSession(_tree(), note_id=NOTE)
    nodes = (_node(-10, None, 0, "A"), _node(-11, -10, 0, "A1"))
    session.push(InsertTree(nodes, None, 1))
    assert [n.content for n in session.tree.children()] == ["Heading", "A", "Capacity"]
    session.history.undo()
    assert session.tree == _tree()
    session.history.redo()
    assert session.tree[-11].parent_id == -10


# Copying


def test_copy_takes_whole_subtrees_once_in_reading_order() -> None:
    tree = _tree()
    copied = clipboard.copy_rows(tree, {6, 3, 2}, _read)  # 3 is inside 2
    assert copied is not None and copied.note_id == NOTE and not copied.cut
    assert [n.id for n in copied.nodes] == [2, 3, 4, 5, 6]
    assert [n.parent_id for n in copied.nodes] == [None, 2, 3, 2, None]
    block = copied.nodes[0]
    assert block.style == Style(size="large", colour="red")
    assert block.marks == (Mark(0, 3, Format.BOLD),) and block.type is NodeType.BLOCK
    picture = copied.nodes[3]
    assert picture.image == b"PNG:notes/7/images/a.png"
    assert all(n.image is None for n in copied.nodes if n.type is not NodeType.IMAGE)
    assert clipboard.copy_rows(tree, {42}, _read) is None


def test_plain_text_indents_two_spaces_a_level() -> None:
    copied = clipboard.copy_rows(_tree(), {1}, _read)
    assert copied is not None
    assert clipboard.plain_text(copied) == (
        "Heading\n  Location\n    Refers to\n    memory\n      Registers\n    [Image]\n"
    )


def test_json_round_trip_keeps_everything() -> None:
    copied = clipboard.copy_rows(_tree(), {1, 6}, _read, cut=True)
    assert copied is not None
    assert clipboard.from_json(clipboard.to_json(copied)) == copied
    assert clipboard.from_json(clipboard.to_json(copied).encode()) == copied


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        '{"version": 99, "note_id": 1, "nodes": []}',
        '{"version": 1, "note_id": 1, "nodes": []}',
        '{"version": 1, "note_id": "x", "nodes": [{}]}',
        '{"version": 1, "note_id": 1, "nodes": [{"id": 1, "parent_id": 5, "type": "line",'
        ' "content": "a"}]}',
        '{"version": 1, "note_id": 1, "nodes": [{"id": 1, "type": "nope", "content": "a"}]}',
        '{"version": 1, "note_id": 1, "nodes": [{"id": 1, "type": "image", "content": "",'
        ' "image": "%%%"}]}',
    ],
)
def test_damaged_clipboard_data_is_not_rows(text: str) -> None:
    assert clipboard.from_json(text) is None


def test_stored_marks_are_cleaned_on_reading() -> None:
    data = {
        "version": 1,
        "note_id": NOTE,
        "nodes": [
            {"id": 1, "type": "line", "content": "abc", "marks": '[[1, 99, "bold"]]'},
        ],
    }
    copied = clipboard.from_json(json.dumps(data))
    assert copied is not None
    assert copied.nodes[0].marks == (Mark(1, 3, Format.BOLD),)


# Pasting


def test_paste_in_the_same_note_keeps_pages_with_new_ids() -> None:
    copied = clipboard.copy_rows(_tree(), {2}, _read)
    assert copied is not None
    nodes = clipboard.paste_nodes(
        copied, note_id=NOTE, new_id=_counter(), picture=lambda n: "new.png"
    )
    assert [n.id for n in nodes] == [-1, -2, -3, -4]
    assert [n.parent_id for n in nodes] == [None, -1, -2, -1]
    assert [n.source_page for n in nodes] == [3, 3, 3, 3]
    assert nodes[0].marks == (Mark(0, 3, Format.BOLD),)
    assert nodes[0].style == Style(size="large", colour="red")
    assert nodes[3].image_path == "new.png" and nodes[0].image_path is None
    tree = insert_tree(_tree(), nodes, 1, 1)
    assert [n.content for n in tree.children(1)] == ["Location", "Location"]


def test_paste_in_another_note_drops_source_pages() -> None:
    copied = clipboard.copy_rows(_tree(), {2}, _read)
    assert copied is not None
    nodes = clipboard.paste_nodes(copied, note_id=OTHER, new_id=_counter(), picture=lambda n: None)
    assert {n.note_id for n in nodes} == {OTHER}
    assert {n.source_page for n in nodes} == {None}
    assert [n.type for n in nodes] == [
        NodeType.BLOCK,
        NodeType.LINE,
        NodeType.LINE,
        NodeType.IMAGE,
    ]


def test_a_cut_pasted_back_into_its_note_is_a_move() -> None:
    tree = _tree()
    copied = clipboard.copy_rows(tree, {2}, _read, cut=True)
    assert copied is not None
    assert not clipboard.is_move(tree, copied, NOTE)  # the rows are still there
    cut = drop_block(tree, 2)
    assert clipboard.is_move(cut, copied, NOTE)
    assert not clipboard.is_move(cut, copied, OTHER)
    nodes = clipboard.paste_nodes(copied, note_id=NOTE, new_id=None, picture=lambda n: None)
    moved = insert_tree(cut, nodes, None, 2)
    assert [n.id for n in moved.walk()] == [1, 6, 2, 3, 4, 5]
    assert moved[3].source_page == 3
    plain = clipboard.copy_rows(tree, {2}, _read)
    assert plain is not None and not clipboard.is_move(cut, plain, NOTE)  # a copy, not a cut


def test_text_from_other_apps_makes_a_block_per_line() -> None:
    nodes = clipboard.text_rows("• First\n\n  - Second  \r\nThird", note_id=NOTE, new_id=_counter())
    assert [n.content for n in nodes] == ["First", "Second", "Third"]
    assert {n.type for n in nodes} == {NodeType.BLOCK}
    assert {n.source_page for n in nodes} == {None}
    assert clipboard.text_rows("  \n", note_id=NOTE, new_id=_counter()) == ()


def test_placement_is_after_the_row_or_first_inside_the_hoisted_one() -> None:
    tree = _tree()
    assert clipboard.placement(tree, 2, None) == (1, 1)
    assert clipboard.placement(tree, 6, None) == (None, 2)
    assert clipboard.placement(tree, 2, 2) == (2, 0)
