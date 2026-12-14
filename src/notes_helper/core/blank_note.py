"""Blank notes (task 4.6): notes the student writes from scratch, with no lecture PDF.
Must not import Qt.

A new blank note is stored as a note row only: no PDF and no nodes. Until its first Save
it opens straight in edit mode on ``starting_tree``: a chapter holding the title, with one
empty block under it. The tree is rebuilt the same way each time (same ids), so the
autosaved draft of a note never saved is compared with it like any other draft, and a
crash before the first Save recovers the note.

Save stores the tree even if nothing was typed: the student named the note on purpose,
and a stored note always has at least one node, so it is never new again. Leaving a new
note untouched (Cancel, another note, Back, closing the app) deletes it.
"""

from __future__ import annotations

from typing import Final

from notes_helper.core.model import Node, NodeType, Note, Style, TreeNode
from notes_helper.core.tree import Tree

DEFAULT_TITLE: Final = "Untitled note"
CHAPTER_ID: Final = -1  # new nodes have negative ids until Save
BLOCK_ID: Final = -2


def note_title(typed: str) -> str:
    """The title for a new note: what was typed, or the default if that is blank."""
    return typed.strip() or DEFAULT_TITLE


def is_new_note(note: Note, stored: list[TreeNode]) -> bool:
    """True for a blank note not saved yet: no PDF, and ``stored`` (its nodes) is empty."""
    return note.source_pdf is None and not stored


def starting_tree(note_id: int, title: str) -> Tree:
    """What a new note starts with: a chapter holding ``title``, so it shows like any
    lecture's chapter, and one empty block under it to type in. Nothing came from a PDF,
    so neither node has a source page."""

    def node(node_id: int, parent_id: int | None, type: NodeType, content: str) -> Node:
        return Node(
            id=node_id,
            note_id=note_id,
            parent_id=parent_id,
            position=0,
            type=type,
            content=content,
            style=Style(),
            source_page=None,
            image_path=None,
        )

    return Tree(
        [
            node(CHAPTER_ID, None, NodeType.CHAPTER, title),
            node(BLOCK_ID, CHAPTER_ID, NodeType.BLOCK, ""),
        ]
    )
