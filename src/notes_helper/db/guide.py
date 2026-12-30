"""Storing the Getting started notebook (task 5.3).

``create_guide_notebook`` writes the notes of ``core.guide.guide_notes`` as a normal
notebook: one note each, with no PDF, made of real nodes. It is all one transaction, so a
failure leaves no half-made notebook behind.

Its pictures (task 9.18) are copied into each note's own folder, as an imported note's are, so
that whatever the student does to the sandbox never touches the app's files. A picture that
cannot be copied is left out: the guide must never stop the app from starting.
"""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from notes_helper.core.guide import GUIDE_NOTEBOOK_NAME, GuideNode, GuideNote
from notes_helper.core.model import Notebook, Style
from notes_helper.db.files import IMAGES_DIR, NOTES_DIR
from notes_helper.db.repository import Repository


def create_guide_notebook(
    repo: Repository,
    notes: Sequence[GuideNote],
    name: str = GUIDE_NOTEBOOK_NAME,
    *,
    library_dir: Path | None = None,
    pictures: Path | None = None,
) -> Notebook:
    """``pictures``: the folder the guide's pictures are in, copied into ``library_dir``.
    Without them the notes have no pictures."""

    def add(note_id: int, nodes: Sequence[GuideNode], parent_id: int | None) -> None:
        position = 0
        for node in nodes:
            image_path = None
            if node.picture:
                if library_dir is not None and pictures is not None:
                    image_path = _copy_picture(pictures / node.picture, library_dir, note_id)
                if image_path is None:
                    continue
            stored = repo.add_node(
                note_id,
                node.type,
                node.content,
                parent_id=parent_id,
                position=position,
                style=Style(callout=node.callout),
                image_path=image_path,
                marks=node.marks,
            )
            position += 1
            add(note_id, node.children, stored.id)

    with repo.transaction():
        notebook = repo.create_notebook(name)
        for guide_note in notes:
            note = repo.create_note(notebook.id, guide_note.title)
            add(note.id, guide_note.nodes, None)
    return notebook


def _copy_picture(source: Path, library_dir: Path, note_id: int) -> str | None:
    """Copy ``source`` into the note's folder. Its path as it is stored, or None."""
    stored = PurePosixPath(NOTES_DIR, str(note_id), IMAGES_DIR, source.name)
    target = library_dir / stored
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    except OSError:
        return None
    return str(stored)
