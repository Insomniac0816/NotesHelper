"""Undo history kept across Save (task 6.10). Must not import Qt.

When Save leaves edit mode the note's history is kept here, in memory for this run of
the app only, and given back the next time the note is edited, so Ctrl/Cmd+Z can step
back past the Save. After a restart, version history is the safety net.

Only the ``KEPT_NOTES`` most recently saved notes keep their history; the one saved
longest ago goes first. Each kept history stays uncapped.

A history is given back only while the note stored is still the one it was kept with:
the same tree and the same title. Anything that changed the note outside edit mode (a
version restore, a backup restore, a rename from the sidebar) drops it, as does a note
deleted.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from typing import Final

from notes_helper.core.tree import Tree

KEPT_NOTES: Final = 10
"""How many notes keep their undo history after Save."""


class KeptHistories[T]:
    """Kept values (a note's history and what goes with it) by note id, with the tree
    and title the note was saved as. The least recently kept goes first past ``limit``."""

    def __init__(self, limit: int = KEPT_NOTES) -> None:
        self._limit = limit
        self._kept: OrderedDict[int, tuple[Tree, str, T]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._kept)

    def __contains__(self, note_id: object) -> bool:
        return note_id in self._kept

    def put(self, note_id: int, tree: Tree, title: str, value: T) -> None:
        """Keep ``value`` for the note saved as ``tree`` and ``title``; it becomes the
        most recently kept."""
        self._kept.pop(note_id, None)
        self._kept[note_id] = (tree, title, value)
        while len(self._kept) > self._limit:
            self._kept.popitem(last=False)

    def get(self, note_id: int, tree: Tree, title: str) -> T | None:
        """The value kept for the note if it is still stored as ``tree`` and ``title``.
        If it is not, the value is dropped and None returned."""
        entry = self._kept.get(note_id)
        if entry is None:
            return None
        kept_tree, kept_title, value = entry
        if kept_tree != tree or kept_title != title:
            del self._kept[note_id]
            return None
        return value

    def change(self, note_id: int, change: Callable[[Tree, T], tuple[Tree, T]]) -> None:
        """Put ``change(tree, value)`` in place of what is kept for the note, if anything is:
        the stored note was changed the same way (titles of links, task 9.9)."""
        entry = self._kept.get(note_id)
        if entry is not None:
            tree, title, value = entry
            tree, value = change(tree, value)
            self._kept[note_id] = (tree, title, value)

    def drop(self, note_id: int) -> None:
        self._kept.pop(note_id, None)

    def clear(self) -> None:
        self._kept.clear()
