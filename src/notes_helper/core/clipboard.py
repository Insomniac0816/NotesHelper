"""Copy, cut and paste of whole rows (task 6.5). Must not import Qt.

Copying takes each selected node's whole subtree (``toolbar.outermost``) into a
``Copied``: what each node is (type, text, style, marks, source page) and each picture's
file bytes, read at copy time, because the file may be gone by the time of the paste (a
cut picture pasted before Save, or a note saved in between).

The clipboard carries it twice: as JSON under ``MIME_TYPE`` for this app, and as plain
text for other apps (``plain_text``: one line per row, indented two spaces a level; a table
is one line per table row, its cells separated by tabs, as spreadsheets paste them; a cell
with line breaks is in quotes, as they expect).

Pasting gives every node a new id and the target note's id; ``source_page`` is kept only
in the note copied from. A cut pasted back into the note it was cut from, while its rows
are still gone, keeps their ids (``is_move``): the paste is a move, not a copy.

Text pasted from other apps makes one block per non-empty line (``text_rows``).
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, replace
from typing import Any, Final

from notes_helper.core import marks as fmt
from notes_helper.core.drawing import description, read_drawing
from notes_helper.core.editing import pasted_lines
from notes_helper.core.links import repointed
from notes_helper.core.marks import Marks
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.table import Table
from notes_helper.core.text_selection import TextSpan, text_of
from notes_helper.core.toolbar import outermost
from notes_helper.core.tree import Tree

MIME_TYPE: Final = "application/x-notes-helper-rows"
FORMAT_VERSION: Final = 1
INDENT: Final = "  "
IMAGE_TEXT: Final = "[Image]"  # a picture with no caption, in plain text


@dataclass(frozen=True)
class CopiedNode:
    id: int  # its id in the note copied from
    parent_id: int | None  # None for a root of the copy (its parent was not copied)
    type: NodeType
    content: str
    style: Style
    marks: Marks
    source_page: int | None
    image_path: str | None
    image: bytes | None = None  # the picture file, if it could be read
    graph: str | None = None  # the source of a graph (task 8.10) or a chart (9.21)


@dataclass(frozen=True)
class Copied:
    note_id: int  # the note copied from
    nodes: tuple[CopiedNode, ...]  # in reading order, each parent before its children
    cut: bool = False


def copy_rows(
    tree: Tree,
    ids: Collection[int],
    read_image: Callable[[str], bytes | None],
    *,
    cut: bool = False,
) -> Copied | None:
    """The selected nodes with their subtrees, or None if none of ``ids`` is in the
    tree. ``read_image`` gives a picture file's bytes from its stored path (None if it
    cannot)."""
    tops = outermost(tree, ids)
    if not tops:
        return None
    nodes: list[CopiedNode] = []
    for top in tops:
        for node in tree.subtree(top):
            image = None
            if node.type is NodeType.IMAGE and node.image_path is not None:
                image = read_image(node.image_path)
            nodes.append(
                CopiedNode(
                    id=node.id,
                    parent_id=None if node.id == top else node.parent_id,
                    type=node.type,
                    content=node.content,
                    style=node.style,
                    marks=node.marks,
                    source_page=node.source_page,
                    image_path=node.image_path,
                    image=image,
                    graph=node.graph,
                )
            )
    return Copied(tree[tops[0]].note_id, tuple(nodes), cut=cut)


# Plain text


def plain_text(copied: Copied) -> str:
    """The rows as other apps get them: one line per row, two spaces of indent for each
    level below the first; a line break inside a row starts a line at the same indent.
    A picture shows its caption, or ``[Image]``."""
    depth: dict[int, int] = {}
    lines: list[str] = []
    for node in copied.nodes:
        level = 0 if node.parent_id is None else depth.get(node.parent_id, -1) + 1
        depth[node.id] = level
        text = node.content
        if node.type is NodeType.TABLE:
            lines += [INDENT * level + row for row in table_lines(Table.from_json(text))]
            continue
        if node.type is NodeType.IMAGE:
            text = text.strip() or _picture_text(node)
        for part in text.splitlines() or [""]:
            lines.append(INDENT * level + part)
    return "\n".join(lines) + "\n"


def selected_text(parts: Iterable[tuple[Node, TextSpan]]) -> str:
    """The text selected while reading (task 9.28): a line for each row, as it is written; a
    whole table as in ``plain_text``."""
    lines: list[str] = []
    for node, span in parts:
        text = text_of(node)
        if node.type is NodeType.TABLE and (span.start, span.end) == (0, len(text)):
            lines += table_lines(Table.from_json(node.content))
        else:
            lines.append(text[span.start : span.end])
    return "\n".join(lines)


def table_lines(table: Table) -> list[str]:
    """A table as spreadsheets take it: a line for each row, a tab between cells."""
    return ["\t".join(_spreadsheet_cell(c) for c in row) for row in table.rows]


def _spreadsheet_cell(text: str) -> str:
    """A table cell in tab-separated text: in quotes if it holds a line break."""
    return '"' + text.replace('"', '""') + '"' if "\n" in text else text


# Storage on the clipboard


def _picture_text(node: CopiedNode) -> str:
    """A picture without a caption, or a graph or chart, which can say what it draws."""
    return IMAGE_TEXT if node.graph is None else f"[{description(read_drawing(node.graph))}]"


def to_json(copied: Copied) -> str:
    return json.dumps(
        {
            "version": FORMAT_VERSION,
            "note_id": copied.note_id,
            "cut": copied.cut,
            "nodes": [
                {
                    "id": n.id,
                    "parent_id": n.parent_id,
                    "type": n.type.value,
                    "content": n.content,
                    "style": n.style.to_json(),
                    "marks": fmt.to_json(n.marks),
                    "source_page": n.source_page,
                    "image_path": n.image_path,
                    "image": None if n.image is None else base64.b64encode(n.image).decode(),
                    "graph": n.graph,
                }
                for n in copied.nodes
            ],
        },
        separators=(",", ":"),
    )


def from_json(text: str | bytes) -> Copied | None:
    """The rows read back from the clipboard, or None if the data is not rows this
    version can read (another version, damaged, or not ours)."""
    try:
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("version") != FORMAT_VERSION:
            return None
        nodes = tuple(_node(item) for item in data["nodes"])
        note_id = data["note_id"]
        if not isinstance(note_id, int) or not nodes or not _well_formed(nodes):
            return None
        return Copied(note_id, nodes, cut=data.get("cut") is True)
    except (ValueError, KeyError, TypeError, binascii.Error):
        return None


def _node(item: Any) -> CopiedNode:
    if not isinstance(item, dict):
        raise TypeError("a node must be an object")
    image = item.get("image")
    page = item.get("source_page")
    path = item.get("image_path")
    parent = item.get("parent_id")
    graph = item.get("graph")  # none in rows copied before 8.10
    if not isinstance(item["id"], int) or not (parent is None or isinstance(parent, int)):
        raise TypeError("ids must be numbers")
    if not (page is None or isinstance(page, int)) or not (path is None or isinstance(path, str)):
        raise TypeError("bad page or image path")
    content = item["content"]
    if not isinstance(content, str):
        raise TypeError("content must be text")
    kind = NodeType(item["type"])
    marks = fmt.normalise(fmt.from_json(item.get("marks")), len(content))
    return CopiedNode(
        id=item["id"],
        parent_id=parent,
        type=kind,
        content=content,
        style=Style.from_json(item.get("style") or ""),
        marks=() if kind is NodeType.IMAGE else marks,
        source_page=page,
        image_path=path if kind is NodeType.IMAGE else None,
        image=base64.b64decode(image, validate=True) if isinstance(image, str) else None,
        # Read and written again: the database refuses a source that is not JSON.
        graph=read_drawing(graph).to_json()
        if kind is NodeType.IMAGE and isinstance(graph, str)
        else None,
    )


def _well_formed(nodes: Iterable[CopiedNode]) -> bool:
    """Ids are unique and every parent comes before its children."""
    seen: set[int] = set()
    for node in nodes:
        if node.id in seen or (node.parent_id is not None and node.parent_id not in seen):
            return False
        seen.add(node.id)
    return True


# Pasting


def _is_picture(node: CopiedNode) -> bool:
    """An image with a picture file: a graph (task 8.10) has none."""
    return node.type is NodeType.IMAGE and node.graph is None


def is_move(tree: Tree, copied: Copied, note_id: int) -> bool:
    """True if pasting ``copied`` into ``tree`` (note ``note_id``) moves the rows back:
    they were cut from this note and none of them is in it now."""
    return copied.cut and copied.note_id == note_id and not any(n.id in tree for n in copied.nodes)


def paste_nodes(
    copied: Copied,
    *,
    note_id: int,
    new_id: Callable[[], int] | None,
    picture: Callable[[CopiedNode], str | None],
) -> tuple[Node, ...]:
    """The nodes to insert into note ``note_id``, in reading order (for
    ``InsertTree``). ``new_id`` hands out the new ids; None keeps the copied ones (a
    move). ``picture`` gives a picture node's ``image_path`` in the target note."""
    same_note = copied.note_id == note_id
    ids: dict[int, int] = {}
    out: list[Node] = []
    for node in copied.nodes:
        node_id = node.id if new_id is None else new_id()
        ids[node.id] = node_id
        out.append(
            Node(
                id=node_id,
                note_id=note_id,
                parent_id=None if node.parent_id is None else ids[node.parent_id],
                position=0,
                type=node.type,
                content=node.content,
                style=node.style,
                source_page=node.source_page if same_note else None,
                image_path=picture(node) if _is_picture(node) else None,
                marks=node.marks,
                graph=node.graph,
            )
        )
    if copied.cut and new_id is not None:  # links among rows moved to another note go along (9.9)
        out = [replace(node, marks=repointed(node.marks, ids)) for node in out]
    return tuple(out)


def text_rows(text: str, *, note_id: int, new_id: Callable[[], int]) -> tuple[Node, ...]:
    """Text from another app as blocks, one per non-empty line (bullets dropped)."""
    return tuple(
        Node(
            id=new_id(),
            note_id=note_id,
            parent_id=None,
            position=0,
            type=NodeType.BLOCK,
            content=line,
            style=Style(),
            source_page=None,
            image_path=None,
        )
        for line in pasted_lines(text)
    )


def placement(tree: Tree, after_id: int, hoist: int | None) -> tuple[int | None, int]:
    """Where pasted rows go: (parent, index) right after ``after_id`` and its subtree,
    as its siblings; inside it, first, if it is the hoisted node (task 6.2)."""
    if after_id == hoist:
        return after_id, 0
    node = tree[after_id]
    return node.parent_id, node.position + 1
