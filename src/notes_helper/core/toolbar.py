"""What the edit toolbar offers, and how its edits act on a selection (task 4.2).
Must not import Qt.

Every toolbar edit takes the selected node ids as a collection, so multi-select (task
4.3) plugs in unchanged. An edit on several nodes is one undo step. Ids that are gone,
or that sit inside another selected node's subtree where that would act twice (indent,
outdent, delete), are skipped.

Pictures pasted or picked while editing are files in the note's ``images`` folder.
``PastedPictures`` keeps their bytes and makes each file exist exactly while a node in
the edited tree shows it: undo removes it, redo writes it back, Cancel removes every one
since the last Save. Pictures the importer saved are never touched.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.core.history import (
    ChangeType,
    Command,
    DropBlock,
    Indent,
    Insert,
    Outdent,
    RemoveLine,
    SetStyle,
)
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree

# Toolbar choices: (stored value, label). None is the default for the node's type.
BLOCK_TYPES: Final[tuple[tuple[NodeType, str], ...]] = (
    (NodeType.CHAPTER, "Chapter"),
    (NodeType.HEADING, "Heading"),
    (NodeType.BLOCK, "Normal Block"),
    (NodeType.LINE, "Line"),
)
SIZES: Final[tuple[tuple[str | None, str], ...]] = (
    (None, "Default"),
    ("small", "Small"),
    ("large", "Large"),
    ("huge", "Huge"),
)
SIZE_SCALE: Final[dict[str, float]] = {"small": 0.85, "large": 1.25, "huge": 1.6}
COLOURS: Final[tuple[tuple[str, str], ...]] = (
    ("white", "White"),
    ("blue", "Blue"),
    ("green", "Green"),
    ("yellow", "Yellow"),
    ("red", "Red"),
)
INSERT_TYPES: Final[tuple[tuple[NodeType, str], ...]] = (
    (NodeType.HEADING, "Heading"),
    (NodeType.BLOCK, "Block"),
    (NodeType.IMAGE, "Image"),
)

NOTES_DIR: Final = "notes"
IMAGES_DIR: Final = "images"  # the same folder the importer uses
PASTED_PREFIX: Final = "pasted-"


def size_scale(size: str | None) -> float:
    """How much bigger than its type's default a node's text is drawn."""
    return SIZE_SCALE.get(size or "", 1.0)


def in_order(tree: Tree, ids: Iterable[int]) -> list[int]:
    """The ids still in the tree, in reading order."""
    wanted = {i for i in ids if i in tree}
    return [n.id for n in tree.walk() if n.id in wanted]


def outermost(tree: Tree, ids: Iterable[int]) -> list[int]:
    """The ids in reading order, leaving out any inside another one's subtree."""
    order = in_order(tree, ids)
    chosen = set(order)
    return [i for i in order if not any(tree.is_ancestor(a, i) for a in chosen if a != i)]


def set_type(tree: Tree, ids: Collection[int], type: NodeType) -> list[Command]:
    """Change the type of each selected text node (pictures keep theirs)."""
    return [ChangeType(i, type) for i in in_order(tree, ids) if tree[i].type is not NodeType.IMAGE]


def set_size(tree: Tree, ids: Collection[int], size: str | None) -> list[Command]:
    return [
        SetStyle(i, replace(tree[i].style, size=size), label="Change size")
        for i in in_order(tree, ids)
    ]


def set_colour(tree: Tree, ids: Collection[int], colour: str | None) -> list[Command]:
    return [
        SetStyle(i, replace(tree[i].style, colour=colour), label="Change colour")
        for i in in_order(tree, ids)
    ]


def indent(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [Indent(i) for i in outermost(tree, ids)]


def outdent(tree: Tree, ids: Collection[int]) -> list[Command]:
    # Last first, so each keeps the siblings after it as they were.
    return [Outdent(i) for i in reversed(outermost(tree, ids))]


def remove_lines(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [RemoveLine(i) for i in in_order(tree, ids)]


def drop_blocks(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [DropBlock(i) for i in outermost(tree, ids)]


def new_node(
    tree: Tree,
    after_id: int,
    node_id: int,
    type: NodeType,
    *,
    image_path: str | None = None,
) -> Insert:
    """A new empty node of ``type`` right after ``after_id`` (and its subtree)."""
    after = tree[after_id]
    node = Node(
        id=node_id,
        note_id=after.note_id,
        parent_id=after.parent_id,
        position=0,
        type=type,
        content="",
        style=Style(),
        source_page=None,
        image_path=image_path,
    )
    label = "Paste picture" if type is NodeType.IMAGE else f"Insert {type.value}"
    return Insert(node, after.parent_id, after.position + 1, label=label)


def last_selected(tree: Tree, ids: Collection[int]) -> int | None:
    """Where an insert goes after: the last selected node in reading order."""
    order = in_order(tree, ids)
    return order[-1] if order else None


@dataclass(frozen=True)
class Picture:
    stored: str  # the image_path stored on the node, relative to the library folder
    data: bytes  # the PNG


class PastedPictures:
    """The PNG files pasted in one edit session, kept in step with the edited tree."""

    def __init__(self, library_dir: Path, note_id: int) -> None:
        self._library_dir = library_dir
        self._note_id = note_id
        self._pictures: dict[str, bytes] = {}

    def new(self, data: bytes) -> Picture:
        """A name for a new pasted PNG in the note's images folder. Nothing is written
        until ``sync`` sees a node showing it."""
        name = f"{PASTED_PREFIX}{uuid.uuid4().hex[:12]}.png"
        stored = str(PurePosixPath(NOTES_DIR, str(self._note_id), IMAGES_DIR, name))
        self._pictures[stored] = data
        return Picture(stored, data)

    def adopt(self, draft: Tree, saved: Tree) -> None:
        """Resuming a draft: pictures pasted before (shown in the draft, not in the
        saved note) are ours again, so Cancel still removes them."""
        kept = {n.image_path for n in saved.walk()}
        for node in draft.walk():
            stored = node.image_path
            if stored is None or stored in kept:
                continue
            if not PurePosixPath(stored).name.startswith(PASTED_PREFIX):
                continue
            path = self.path(stored)
            if path.is_file():
                self._pictures[stored] = path.read_bytes()

    def path(self, stored: str) -> Path:
        return self._library_dir / Path(stored)

    @property
    def stored(self) -> frozenset[str]:
        return frozenset(self._pictures)

    def sync(self, tree: Tree) -> None:
        """Write each pasted picture a node shows, and delete the others."""
        shown = {n.image_path for n in tree.walk()}
        for stored, data in self._pictures.items():
            path = self.path(stored)
            if stored in shown:
                if not path.is_file():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            else:
                path.unlink(missing_ok=True)

    def forget(self) -> None:
        """Save: the files shown now belong to the note; stop tracking them."""
        self._pictures.clear()
