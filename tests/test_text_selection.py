"""Text selected while reading (task 9.28): what of each node is in it, what a highlight does to
it, and the text it copies. No Qt."""

from __future__ import annotations

import pytest

from notes_helper.core import toolbar
from notes_helper.core.clipboard import selected_text
from notes_helper.core.history import EditSession
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.table import Table
from notes_helper.core.text_selection import TextPlace, TextSelection, TextSpan, part, text_of
from notes_helper.core.tree import Tree

YELLOW, GREEN = Format.HIGHLIGHT_YELLOW, Format.HIGHLIGHT_GREEN
TABLE = Table((("Name", "Size"), ("Cache", "64\nKB")), header=True)


def _node(node_id: int, kind: NodeType, content: str, marks: tuple[Mark, ...] = ()) -> Node:
    return Node(
        id=node_id,
        note_id=1,
        parent_id=None,
        position=node_id - 1,
        type=kind,
        content=content,
        style=Style(),
        source_page=None,
        image_path=None,
        marks=marks,
    )


NODES = {
    n.id: n
    for n in (
        _node(1, NodeType.LINE, "first line"),
        _node(2, NodeType.EQUATION, "x^2"),
        _node(3, NodeType.IMAGE, "a caption"),
        _node(4, NodeType.TABLE, TABLE.to_json()),
        _node(5, NodeType.LINE, ""),
        _node(6, NodeType.LINE, "last line"),
    )
}
ORDER = {node_id: at for at, node_id in enumerate(NODES)}


def _spans(anchor: tuple[int, int], end: tuple[int, int]) -> list[TextSpan]:
    ends = TextSelection(TextPlace(*anchor), TextPlace(*end)).ordered(ORDER)
    assert ends is not None
    first, last = ends
    between = [i for i in NODES if ORDER[first.node_id] <= ORDER[i] <= ORDER[last.node_id]]
    return [span for i in between if (span := part(NODES[i], first, last)) is not None]


@pytest.mark.parametrize("backwards", [False, True])
def test_over_every_kind_of_node(backwards: bool) -> None:
    ends = [(1, 6), (6, 4)]
    if backwards:
        ends.reverse()
    size = len(TABLE.cell_text())
    assert _spans(*ends) == [
        TextSpan(1, 6, 10),
        TextSpan(2, 0, 3),
        TextSpan(4, 0, size),
        TextSpan(6, 0, 4),
    ]


def test_inside_one_row() -> None:
    assert _spans((1, 8), (1, 2)) == [TextSpan(1, 2, 8)]
    assert _spans((1, 4), (1, 4)) == []
    assert _spans((2, 0), (2, 0)) == [TextSpan(2, 0, 3)]  # an equation is taken whole
    assert _spans((3, 0), (3, 0)) == []


def test_inside_one_cell_and_across_cells() -> None:
    text = TABLE.cell_text()
    cell = text.index("64")
    assert _spans((4, cell), (4, cell + 5)) == [TextSpan(4, cell, cell + 5)]
    assert _spans((4, 1), (4, cell)) == [TextSpan(4, 0, len(text))]


def test_a_place_no_longer_shown() -> None:
    assert TextSelection(TextPlace(1, 0), TextPlace(99, 0)).ordered(ORDER) is None


def test_the_text_copied() -> None:
    parts = [(NODES[s.node_id], s) for s in _spans((1, 6), (6, 4))]
    assert selected_text(parts) == 'line\nx^2\nName\tSize\nCache\t"64\nKB"\nlast'
    cell = text_of(NODES[4]).index("64")
    assert selected_text([(NODES[4], TextSpan(4, cell, cell + 5))]) == "64\nKB"


def test_highlighting_is_one_step_and_leaves_tables_and_pictures() -> None:
    tree = Tree(NODES.values())
    spans = _spans((1, 6), (6, 4))
    session = EditSession(tree, note_id=1)
    session.push_all("Highlight", toolbar.toggle_text_highlight(tree, spans, YELLOW))
    after = session.tree
    assert after[1].marks == (Mark(6, 10, YELLOW),)
    assert after[2].marks == (Mark(0, 3, YELLOW),)
    assert after[3] == tree[3] and after[4] == tree[4]
    assert after[6].marks == (Mark(0, 4, YELLOW),)
    assert toolbar.set_text_highlight(after, spans, YELLOW) == []  # nothing new
    off = toolbar.toggle_text_highlight(after, spans, GREEN)  # all of it has one: it comes off
    session.push_all("Highlight", off)
    assert not any(node.marks for node in session.tree.walk())
    session.history.undo()
    session.history.undo()
    assert session.tree == tree


def test_what_can_take_a_highlight() -> None:
    tree = Tree(NODES.values())
    assert toolbar.can_highlight(tree, [TextSpan(4, 0, 3), TextSpan(1, 0, 1)])
    assert not toolbar.can_highlight(tree, [TextSpan(4, 0, 3), TextSpan(3, 0, 1)])
    assert not toolbar.can_highlight(tree, [])
