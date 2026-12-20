"""Where the crop tool's picture or text goes in the note (task 8.2). Must not import Qt.

The crop tool boxes part of a page in the original PDF pane; its picture or its text is
added to the note as one undo step, each new node keeping the page it came from
(``source_page``). Both go after the row picked (``row_id``: the selected row, else the
row in focus): a picture as a pasted one does (``toolbar.picture_place``, task 6.13), the
lines as pasted rows do (``clipboard.placement``). With no row picked they go at the end
of the note, or of the hoisted node.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from notes_helper.core.clipboard import placement
from notes_helper.core.history import Insert, InsertTree
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.toolbar import picture_place
from notes_helper.core.tree import Tree

PICTURE_LABEL: Final = "Insert cropped image"
TEXT_LABEL: Final = "Extract text"


def _end(hoist: int | None) -> tuple[int | None, int | None]:
    return hoist, None


def cropped_picture(
    tree: Tree,
    row_id: int | None,
    node_id: int,
    image_path: str,
    page: int,
    note_id: int,
    hoist: int | None = None,
) -> Insert:
    """A new picture node showing ``image_path`` (the cropped PNG) from ``page``."""
    if row_id is not None and row_id in tree:
        parent_id, index = picture_place(tree, row_id, hoist)
    else:
        parent_id, index = _end(hoist)
    node = Node(
        id=node_id,
        note_id=note_id,
        parent_id=parent_id,
        position=0,
        type=NodeType.IMAGE,
        content="",
        style=Style(),
        source_page=page,
        image_path=image_path,
    )
    return Insert(node, parent_id, index, label=PICTURE_LABEL)


def cropped_lines(
    tree: Tree,
    row_id: int | None,
    lines: Sequence[str],
    page: int,
    note_id: int,
    new_id: Callable[[], int],
    hoist: int | None = None,
) -> InsertTree | None:
    """New line nodes, one per non-blank text in ``lines``, from ``page``; None if every
    text is blank (an empty line is never inserted)."""
    texts = [text.strip() for text in lines if text.strip()]
    if not texts:
        return None
    where = placement(tree, row_id, hoist) if row_id is not None and row_id in tree else None
    parent_id, index = where if where is not None else _end(hoist)
    nodes = tuple(
        Node(
            id=new_id(),
            note_id=note_id,
            parent_id=None,
            position=0,
            type=NodeType.LINE,
            content=text,
            style=Style(),
            source_page=page,
            image_path=None,
        )
        for text in texts
    )
    return InsertTree(nodes, parent_id, index, label=TEXT_LABEL)
