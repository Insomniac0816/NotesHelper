"""Blank notes (task 4.6): notes the student writes from scratch, with no lecture PDF.
Must not import Qt.

A new blank note is stored as a note row only, titled "Untitled note": no PDF and no
nodes. Until its first Save it opens straight in edit mode on ``starting_tree``: one empty
block to type in. The title is the note's own (renamed in the reader's sidebar), never a
node on the page. The tree is rebuilt the same way each time (same id), so the autosaved
draft of a note never saved is compared with it like any other draft, and a crash before
the first Save recovers the note.

Save stores the tree even if nothing was typed, so a stored note always has at least one
node and is never new again. Leaving a new note untouched (Cancel, another note, the side
rail, closing the app) deletes it; renaming it counts as touching it.
"""

from __future__ import annotations

from typing import Final

from notes_helper.core.model import Node, NodeType, Note, Style, TreeNode
from notes_helper.core.tree import Tree

DEFAULT_TITLE: Final = "Untitled note"
BLOCK_ID: Final = -1  # new nodes have negative ids until Save


def is_new_note(note: Note, stored: list[TreeNode]) -> bool:
    """True for a blank note not saved yet: no PDF, and ``stored`` (its nodes) is empty."""
    return note.source_pdf is None and not stored


def starting_tree(note_id: int) -> Tree:
    """What a new note starts with: one empty block to type in. Nothing came from a PDF,
    so it has no source page."""
    block = Node(
        id=BLOCK_ID,
        note_id=note_id,
        parent_id=None,
        position=0,
        type=NodeType.BLOCK,
        content="",
        style=Style(),
        source_page=None,
        image_path=None,
    )
    return Tree([block])
