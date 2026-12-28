"""Text selected while reading (task 9.28). Must not import Qt.

A selection is two places, each a node id and an index into that node's text, so it does not
need the rows to be widgets (task 9.10). ``part`` says how much of one node is in it:

- a text row: from the first place to the last one, or all of it if the selection goes on;
- a table: the text between two places in one cell, else the whole table;
- an equation: always the whole of it;
- a picture, graph, chart or diagram: nothing. It is passed over, its caption too.

A table's text can be copied and not highlighted: its cells are plain text.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from notes_helper.core.model import Node, NodeType
from notes_helper.core.table import Table


@dataclass(frozen=True)
class TextPlace:
    node_id: int
    index: int  # in ``text_of`` the node


@dataclass(frozen=True)
class TextSpan:
    """Part of one node's text: ``[start, end)``, never empty."""

    node_id: int
    start: int
    end: int


@dataclass(frozen=True)
class TextSelection:
    anchor: TextPlace  # where the drag started
    end: TextPlace  # where it is now, before or after the anchor

    def ordered(self, at: Mapping[int, int]) -> tuple[TextPlace, TextPlace] | None:
        """The two places in reading order (``at``: each shown node's place down the page).
        None if one of them is not shown."""
        if self.anchor.node_id not in at or self.end.node_id not in at:
            return None
        first, last = sorted((self.anchor, self.end), key=lambda p: (at[p.node_id], p.index))
        return first, last


def text_of(node: Node) -> str:
    """The text a selection indexes: a table's is its cell text."""
    return (
        Table.from_json(node.content).cell_text() if node.type is NodeType.TABLE else (node.content)
    )


def part(node: Node, first: TextPlace, last: TextPlace) -> TextSpan | None:
    """What a selection from ``first`` to ``last`` (in reading order) holds of ``node``, one
    of the nodes from the first to the last. None if that is nothing."""
    if node.type is NodeType.IMAGE:
        return None
    text = text_of(node)
    start, end = 0, len(text)
    if node.type is NodeType.TABLE:
        if first.node_id == last.node_id:
            table = Table.from_json(node.content)
            if table.cell_at(first.index)[:2] == table.cell_at(last.index)[:2]:
                start, end = first.index, last.index
    elif node.type is not NodeType.EQUATION:
        if node.id == first.node_id:
            start = min(max(first.index, 0), len(text))
        if node.id == last.node_id:
            end = min(last.index, len(text))
    return TextSpan(node.id, start, end) if start < end else None
