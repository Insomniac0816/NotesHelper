"""The note before or after another in its notebook (task 6.8). Must not import Qt.

Order is the sidebar's: the notebook's notes as the reader lists them (by ``position``).
Going on never wraps round from the last note to the first, nor leaves the notebook.
"""

from __future__ import annotations

from collections.abc import Sequence

from notes_helper.core.model import Note


def neighbour_note(notes: Sequence[Note], note_id: int | None, step: int) -> Note | None:
    """The note ``step`` places from ``note_id`` in ``notes`` (-1: previous, 1: next), or
    None past either end or if ``note_id`` is not one of them."""
    ids = [note.id for note in notes]
    if note_id not in ids:
        return None
    index = ids.index(note_id) + step
    return notes[index] if 0 <= index < len(notes) else None
