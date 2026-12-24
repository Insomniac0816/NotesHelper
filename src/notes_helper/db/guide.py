"""Storing the Getting started notebook (task 5.3).

``create_guide_notebook`` writes the notes of ``core.guide.guide_notes`` as a normal
notebook: one note each, with no PDF, made of real nodes. It is all one transaction, so a
failure leaves no half-made notebook behind.
"""

from __future__ import annotations

from collections.abc import Sequence

from notes_helper.core.guide import GUIDE_NOTEBOOK_NAME, GuideNode, GuideNote
from notes_helper.core.model import Notebook, Style
from notes_helper.db.repository import Repository


def create_guide_notebook(
    repo: Repository, notes: Sequence[GuideNote], name: str = GUIDE_NOTEBOOK_NAME
) -> Notebook:
    with repo.transaction():
        notebook = repo.create_notebook(name)
        for guide_note in notes:
            note = repo.create_note(notebook.id, guide_note.title)
            _add_nodes(repo, note.id, guide_note.nodes, None)
    return notebook


def _add_nodes(
    repo: Repository, note_id: int, nodes: Sequence[GuideNode], parent_id: int | None
) -> None:
    for position, node in enumerate(nodes):
        stored = repo.add_node(
            note_id,
            node.type,
            node.content,
            parent_id=parent_id,
            position=position,
            style=Style(callout=node.callout),
            marks=node.marks,
        )
        _add_nodes(repo, note_id, node.children, stored.id)
